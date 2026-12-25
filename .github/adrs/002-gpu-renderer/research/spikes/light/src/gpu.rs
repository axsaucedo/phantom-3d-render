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
type Picture = Retained<ProtocolObject<dyn MTLTexture>>;

pub struct Gpu {
    pub device: Retained<ProtocolObject<dyn MTLDevice>>,
    queue: Retained<ProtocolObject<dyn MTLCommandQueue>>,
    nearer: Retained<ProtocolObject<dyn MTLDepthStencilState>>,
    samplers: Vec<Retained<ProtocolObject<dyn MTLSamplerState>>>,
    /// Pictures for the sampler of the hardware, colours with their curve and the rest without.
    pub pictures: Vec<Picture>,
}

/// One way to compile the shader.
pub struct Program {
    fill: Retained<ProtocolObject<dyn MTLRenderPipelineState>>,
    terms: Retained<ProtocolObject<dyn MTLComputePipelineState>>,
    picture: Retained<ProtocolObject<dyn MTLComputePipelineState>>,
}

impl Gpu {
    pub fn new() -> Gpu {
        let device = MTLCreateSystemDefaultDevice().expect("no GPU");
        let queue = device.newCommandQueue().unwrap();
        let depth = MTLDepthStencilDescriptor::new();
        // Depth is turned round, and of two at the same depth the first one stays.
        depth.setDepthCompareFunction(MTLCompareFunction::Greater);
        depth.setDepthWriteEnabled(true);
        let nearer = device.newDepthStencilStateWithDescriptor(&depth).unwrap();
        let ways = [MTLSamplerAddressMode::Repeat, MTLSamplerAddressMode::MirrorRepeat, MTLSamplerAddressMode::ClampToEdge];
        let samplers = (0..9).map(|i| {
            let kind = MTLSamplerDescriptor::new();
            kind.setMinFilter(MTLSamplerMinMagFilter::Linear);
            kind.setMagFilter(MTLSamplerMinMagFilter::Linear);
            kind.setSAddressMode(ways[i / 3]);
            kind.setTAddressMode(ways[i % 3]);
            device.newSamplerStateWithDescriptor(&kind).unwrap()
        });
        Gpu { samplers: samplers.collect(), device, queue, nearer, pictures: vec![] }
    }

    /// `on` names the faults and the ways that are true. The mode is safe, relaxed or fast.
    pub fn program(&self, on: &[&str], mode: MTLMathMode, sampler: bool) -> Program {
        let mut text = [if sampler { "#define SAMPLER\n" } else { "" }, include_str!("light.metal"), include_str!("shade.metal")].concat();
        for word in ["FAULT(", "WAY("] {
            while let Some(at) = text.find(word) {
                let end = at + text[at..].find(')').unwrap();
                let value = on.contains(&&text[at + word.len()..end]).to_string();
                text.replace_range(at..=end, &value);
            }
        }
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
        let kernel = |name: &str| self.device.newComputePipelineStateWithFunction_error(&function(name)).unwrap_or_else(|e| panic!("{e}"));
        Program { fill: self.device.newRenderPipelineStateWithDescriptor_error(&plan).unwrap_or_else(|e| panic!("{e}")), terms: kernel("terms"), picture: kernel("picture") }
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

