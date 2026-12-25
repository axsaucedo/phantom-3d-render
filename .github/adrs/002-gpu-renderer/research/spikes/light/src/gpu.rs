//! Everything that talks to Metal, and all the unsafe code.
#![allow(unsafe_code)]

use objc2::rc::{Retained, autoreleasepool};
use objc2::runtime::ProtocolObject;
use objc2_foundation::NSString;
use objc2_metal::*;
use std::ptr::NonNull;

// Metal gives a program no default device without this.
#[link(name = "CoreGraphics", kind = "framework")]
unsafe extern "C" {}

pub type Buffer = Retained<ProtocolObject<dyn MTLBuffer>>;
pub type Picture = Retained<ProtocolObject<dyn MTLTexture>>;

pub struct Gpu {
    pub device: Retained<ProtocolObject<dyn MTLDevice>>,
    queue: Retained<ProtocolObject<dyn MTLCommandQueue>>,
    /// Which of two triangles stays: the nearer and then the first, the farther and then the last, and both with the other of two that are equal.
    keep: Vec<Retained<ProtocolObject<dyn MTLDepthStencilState>>>,
    /// The fault that the second of two equal triangles wins.
    pub twins: bool,
    samplers: Vec<Retained<ProtocolObject<dyn MTLSamplerState>>>,
    /// Pictures for the sampler of the hardware, colours with their curve and the rest without.
    pub pictures: Vec<Picture>,
}

/// One way to compile the shader.
pub struct Program {
    fill: Retained<ProtocolObject<dyn MTLRenderPipelineState>>,
    layer: Retained<ProtocolObject<dyn MTLRenderPipelineState>>,
    terms: Retained<ProtocolObject<dyn MTLComputePipelineState>>,
    picture: Retained<ProtocolObject<dyn MTLComputePipelineState>>,
}

impl Gpu {
    pub fn new() -> Gpu {
        let device = MTLCreateSystemDefaultDevice().expect("no GPU");
        let queue = device.newCommandQueue().unwrap();
        // Depth is turned round, and of two at the same depth the first one stays.
        let keep = [MTLCompareFunction::Greater, MTLCompareFunction::LessEqual, MTLCompareFunction::GreaterEqual, MTLCompareFunction::Less].map(|how| {
            let depth = MTLDepthStencilDescriptor::new();
            depth.setDepthCompareFunction(how);
            depth.setDepthWriteEnabled(true);
            device.newDepthStencilStateWithDescriptor(&depth).unwrap()
        });
        let ways = [MTLSamplerAddressMode::Repeat, MTLSamplerAddressMode::MirrorRepeat, MTLSamplerAddressMode::ClampToEdge];
        let samplers = (0..9).map(|i| {
            let kind = MTLSamplerDescriptor::new();
            kind.setMinFilter(MTLSamplerMinMagFilter::Linear);
            kind.setMagFilter(MTLSamplerMinMagFilter::Linear);
            kind.setSAddressMode(ways[i / 3]);
            kind.setTAddressMode(ways[i % 3]);
            device.newSamplerStateWithDescriptor(&kind).unwrap()
        });
        Gpu { samplers: samplers.collect(), device, queue, keep: keep.into(), twins: false, pictures: vec![] }
    }

    /// `on` names the faults and the ways that are true. The mode is safe, relaxed or fast.
    pub fn program(&self, on: &[&str], mode: MTLMathMode, sampler: bool) -> Program {
        let mut text = [if sampler { "#define SAMPLER\n" } else if on.contains(&"safe_uv") { "#define SAFE_UV\n" } else { "" }, include_str!("light.metal"), include_str!("shade.metal")].concat();
        for word in ["FAULT(", "WAY("] {
            while let Some(at) = text.find(word) {
                let end = at + text[at..].find(')').unwrap();
                let value = on.contains(&&text[at + word.len()..end]).to_string();
                text.replace_range(at..=end, &value);
            }
        }
        text = text.replace("MARK", on.iter().find_map(|o| o.strip_prefix("mark")).unwrap_or("1"));
        let options = MTLCompileOptions::new();
        options.setMathMode(mode);
        let fast = mode == MTLMathMode::Fast;
        options.setMathFloatingPointFunctions(if fast { MTLMathFloatingPointFunctions::Fast } else { MTLMathFloatingPointFunctions::Precise });
        let library = self.device.newLibraryWithSource_options_error(&NSString::from_str(&text), Some(&options)).unwrap_or_else(|e| panic!("{e}"));
        let function = |name: &str| library.newFunctionWithName(&NSString::from_str(name)).unwrap();
        let plan = MTLRenderPipelineDescriptor::new();
        plan.setVertexFunction(Some(&function("corner")));
        plan.setFragmentFunction(Some(&function("seen")));
        // SAFETY: a pipeline has 8 of these.
        unsafe { plan.colorAttachments().objectAtIndexedSubscript(0) }.setPixelFormat(MTLPixelFormat::R32Uint);
        plan.setDepthAttachmentPixelFormat(MTLPixelFormat::Depth32Float);
        let fill = self.device.newRenderPipelineStateWithDescriptor_error(&plan).unwrap_or_else(|e| panic!("{e}"));
        plan.setFragmentFunction(Some(&function("layer")));
        let layer = self.device.newRenderPipelineStateWithDescriptor_error(&plan).unwrap_or_else(|e| panic!("{e}"));
        let kernel = |name: &str| self.device.newComputePipelineStateWithFunction_error(&function(name)).unwrap_or_else(|e| panic!("{e}"));
        Program { fill, layer, terms: kernel("terms"), picture: kernel("picture") }
    }

    /// A copy of the data in memory that both can read. Never empty, since Metal has no empty buffers.
    pub fn buffer<T: Copy>(&self, data: &[T]) -> Buffer {
        if data.is_empty() {
            return self.room(256);
        }
        // SAFETY: Metal copies as many bytes as the slice has.
        unsafe { self.device.newBufferWithBytes_length_options(NonNull::from(data).cast(), size_of_val(data), MTLResourceOptions::StorageModeShared) }.expect("no room on the GPU")
    }

    pub fn room(&self, bytes: usize) -> Buffer {
        self.device.newBufferWithLength_options(bytes, MTLResourceOptions::StorageModeShared).expect("no room on the GPU")
    }

    fn kind(&self, format: MTLPixelFormat, width: usize, height: usize) -> Retained<MTLTextureDescriptor> {
        // SAFETY: only the size is not checked, and a wrong one gives no texture.
        unsafe { MTLTextureDescriptor::texture2DDescriptorWithPixelFormat_width_height_mipmapped(format, width, height, false) }
    }

    pub fn upload(&mut self, texels: &[u32], width: usize, height: usize, sixteen: bool, color: bool) {
        let format = if sixteen { MTLPixelFormat::RGBA16Unorm } else if color { MTLPixelFormat::RGBA8Unorm_sRGB } else { MTLPixelFormat::RGBA8Unorm };
        let picture = self.device.newTextureWithDescriptor(&self.kind(format, width, height)).unwrap();
        let row = width * if sixteen { 8 } else { 4 };
        assert!(texels.len() * 4 == row * height);
        let all = MTLRegion { origin: MTLOrigin { x: 0, y: 0, z: 0 }, size: MTLSize { width, height, depth: 1 } };
        // SAFETY: the slice has all rows, as checked above.
        unsafe { picture.replaceRegion_mipmapLevel_withBytes_bytesPerRow(all, 0, NonNull::from(texels).cast(), row) };
        self.pictures.push(picture);
    }

    /// Fills `width` by `height` points and works out `out`, in pieces of `rows` rows of the result. With `below` it takes the see-through triangles
    /// next in front of those. Gives the time of the GPU for the first pass and each piece, and the numbers of the triangles.
    #[allow(clippy::too_many_arguments)]
    pub fn draw(&self, program: &Program, buffers: &[Buffer; 10], triangles: usize, [width, height]: [usize; 2], smooth: usize, terms: bool, rows: usize, out: &Buffer, below: Option<&Picture>) -> (Vec<f64>, Picture) {
        autoreleasepool(|_| {
            let target = |format, usage| {
                let kind = self.kind(format, width, height);
                kind.setUsage(usage);
                kind.setStorageMode(MTLStorageMode::Private);
                self.device.newTextureWithDescriptor(&kind).expect("no room on the GPU")
            };
            let hits = target(MTLPixelFormat::R32Uint, MTLTextureUsage::RenderTarget | MTLTextureUsage::ShaderRead);
            let pass = MTLRenderPassDescriptor::renderPassDescriptor();
            // SAFETY: a pass has 8 of these.
            let color = unsafe { pass.colorAttachments().objectAtIndexedSubscript(0) };
            color.setTexture(Some(&hits));
            color.setLoadAction(MTLLoadAction::Clear);
            // A sample without one more see-through triangle has to stay without.
            color.setClearColor(MTLClearColor { red: if below.is_some() { f64::from(u32::MAX) } else { 0.0 }, green: 0.0, blue: 0.0, alpha: 0.0 });
            color.setStoreAction(MTLStoreAction::Store);
            let depth = pass.depthAttachment();
            let depths = target(MTLPixelFormat::Depth32Float, MTLTextureUsage::RenderTarget);
            depth.setTexture(Some(&depths));
            depth.setLoadAction(MTLLoadAction::Clear);
            depth.setClearDepth(if below.is_some() { 1.0 } else { 0.0 });
            depth.setStoreAction(MTLStoreAction::DontCare);

            let mut times = vec![];
            let mut run = |commands: &ProtocolObject<dyn MTLCommandBuffer>| {
                commands.commit();
                commands.waitUntilCompleted();
                assert!(commands.status() == MTLCommandBufferStatus::Completed, "{:?}", commands.error());
                times.push(commands.GPUEndTime() - commands.GPUStartTime());
            };
            let commands = self.queue.commandBuffer().unwrap();
            let encoder = commands.renderCommandEncoderWithDescriptor(&pass).unwrap();
            encoder.setRenderPipelineState(if below.is_some() { &program.layer } else { &program.fill });
            encoder.setDepthStencilState(Some(&self.keep[usize::from(below.is_some()) + 2 * usize::from(self.twins)]));
            // SAFETY: the buffers hold what the shader reads: `scene.rs` writes them with the same layout. The scene has `triangles` times three corners.
            unsafe {
                for (i, buffer) in buffers[..9].iter().enumerate() {
                    encoder.setFragmentBuffer_offset_atIndex(Some(buffer), 0, i);
                }
                for (i, picture) in self.pictures.iter().enumerate() {
                    encoder.setFragmentTexture_atIndex(Some(picture), i + 1);
                }
                for (i, sampler) in self.samplers.iter().enumerate() {
                    encoder.setFragmentSamplerState_atIndex(Some(sampler), i);
                }
                if let Some(below) = below {
                    encoder.setFragmentTexture_atIndex(Some(below), 0);
                }
                encoder.setVertexBuffer_offset_atIndex(Some(&buffers[9]), 0, 9);
                if triangles > 0 {
                    encoder.drawPrimitives_vertexStart_vertexCount(MTLPrimitiveType::Triangle, 0, triangles * 3);
                }
            }
            encoder.endEncoding();
            run(&commands);

            let (width, height) = (width / smooth, height / smooth);
            for row in (0..height).step_by(rows) {
                let commands = self.queue.commandBuffer().unwrap();
                let encoder = commands.computeCommandEncoder().unwrap();
                encoder.setComputePipelineState(if terms { &program.terms } else { &program.picture });
                // SAFETY: as above, and `out` has room for every pixel. The bytes of the row are copied at once.
                unsafe {
                    for (i, buffer) in buffers[..9].iter().enumerate() {
                        encoder.setBuffer_offset_atIndex(Some(buffer), 0, i);
                    }
                    for (i, picture) in self.pictures.iter().enumerate() {
                        encoder.setTexture_atIndex(Some(picture), i + 1);
                    }
                    for (i, sampler) in self.samplers.iter().enumerate() {
                        encoder.setSamplerState_atIndex(Some(sampler), i);
                    }
                    encoder.setTexture_atIndex(Some(&hits), 0);
                    encoder.setBuffer_offset_atIndex(Some(out), 0, 10);
                    encoder.setBytes_length_atIndex(NonNull::from(&(row as u32)).cast(), 4, 11);
                }
                encoder.dispatchThreads_threadsPerThreadgroup(MTLSize { width, height: rows.min(height - row), depth: 1 }, MTLSize { width: 16, height: 16, depth: 1 });
                encoder.endEncoding();
                run(&commands);
            }
            (times, hits)
        })
    }

    /// What the GPU wrote. `draw` has waited for it, so nothing writes to it any more.
    pub fn read<T: Copy>(&self, from: &Buffer, count: usize) -> Vec<T> {
        assert!(count * size_of::<T>() <= from.length());
        // SAFETY: there is room for so many, as checked, and only numbers are asked for, for which every bit pattern is one.
        unsafe { std::slice::from_raw_parts(from.contents().cast::<T>().as_ptr(), count) }.to_vec()
    }
}
