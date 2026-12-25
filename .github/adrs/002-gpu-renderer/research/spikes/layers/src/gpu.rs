//! Everything that talks to Metal, and all the unsafe code. Solid triangles first, then a count of the layers, then layer by layer from the back.
#![allow(unsafe_code)]

use objc2::rc::{Retained, autoreleasepool};
use objc2::{msg_send, runtime::ProtocolObject};
use objc2_foundation::NSString;
use objc2_metal::*;
use std::ptr::NonNull;

// Metal gives a program no default device without this.
#[link(name = "CoreGraphics", kind = "framework")]
unsafe extern "C" {}

type Buffer = Retained<ProtocolObject<dyn MTLBuffer>>;
type Picture = Retained<ProtocolObject<dyn MTLTexture>>;
type Pipeline = Retained<ProtocolObject<dyn MTLRenderPipelineState>>;
type Order = Retained<ProtocolObject<dyn MTLDepthStencilState>>;
type Work = Retained<ProtocolObject<dyn MTLCommandBuffer>>;

/// What a piece of work should take at most, in seconds. The same GPU draws the owner's screen.
const PIECE: f64 = 0.004;

pub struct Gpu {
    device: Retained<ProtocolObject<dyn MTLDevice>>,
    queue: Retained<ProtocolObject<dyn MTLCommandQueue>>,
}

/// What stays the same between two tiles of a scene.
pub struct Ready {
    solid: Pipeline,
    layer: Pipeline,
    one: Pipeline,
    most: Pipeline,
    nearest: Order,
    farthest: Order,
    buffers: [Buffer; 5],
    /// Corners of solid triangles, and of see-through ones, which come after them.
    corners: [usize; 2],
    pub size: [usize; 2],
    /// The first is for the solid triangles, the others take turns for the layers.
    pictures: Vec<(Picture, Buffer)>,
    counts: (Picture, Buffer),
    top: Buffer,
    depth: Picture,
}

/// Seconds that the GPU worked: on solid triangles, on the count and on the layers, and on the longest piece.
#[derive(Default, Debug, Clone, Copy)]
pub struct Spent {
    pub solid: f64,
    pub count: f64,
    pub layers: f64,
    pub longest: f64,
    pub most: usize,
}

const NOTHING: u32 = f32::NEG_INFINITY.to_bits();
const FINISHED: u32 = f32::INFINITY.to_bits();

impl Gpu {
    pub fn new() -> Result<Gpu, String> {
        let device = MTLCreateSystemDefaultDevice().ok_or("no GPU to draw on")?;
        let queue = device.newCommandQueue().ok_or("the GPU gives no queue")?;
        Ok(Gpu { device, queue })
    }

    fn room(&self, length: usize) -> Result<Buffer, String> {
        // One spare, since Metal has no empty buffers.
        self.device.newBufferWithLength_options(length.max(16), MTLResourceOptions::StorageModeShared).ok_or(format!("no room for {length} bytes on the GPU"))
    }

    fn buffer<T: Copy>(&self, values: &[T]) -> Result<Buffer, String> {
        let out = self.room(size_of_val(values))?;
        // SAFETY: the buffer is at least as long, is new, and nothing else knows it.
        unsafe { std::ptr::copy_nonoverlapping(values.as_ptr(), out.contents().as_ptr().cast(), values.len()) };
        Ok(out)
    }

    /// A picture in shared memory, or without a number of bytes one that never gets to memory.
    fn picture(&self, format: MTLPixelFormat, [width, height]: [usize; 2], bytes: Option<usize>) -> Result<(Picture, Buffer), String> {
        assert!((1..=16384).contains(&width) && (1..=16384).contains(&height));
        // SAFETY: only the size is not checked, and it is checked above.
        let kind = unsafe { MTLTextureDescriptor::texture2DDescriptorWithPixelFormat_width_height_mipmapped(format, width, height, false) };
        kind.setUsage(if bytes.is_some() { MTLTextureUsage::RenderTarget | MTLTextureUsage::ShaderRead } else { MTLTextureUsage::RenderTarget });
        kind.setStorageMode(if bytes.is_some() { MTLStorageMode::Shared } else { MTLStorageMode::Memoryless });
        let row = row(width, bytes.unwrap_or(0));
        let memory = self.room(row * height)?;
        let made = if bytes.is_some() { memory.newTextureWithDescriptor_offset_bytesPerRow(&kind, 0, row) } else { self.device.newTextureWithDescriptor(&kind) };
        Ok((made.ok_or(format!("no room for {width}x{height} on the GPU"))?, memory))
    }

    /// `turns` pictures take the layers in turn.
    pub fn ready(
        &self,
        faces: &[[f32; 20]],
        pieces: &[(Vec<[f32; 4]>, Vec<u32>); 2],
        cuts: &[[u32; 8]],
        alphas: &[f32],
        size: [usize; 2],
        turns: usize,
        fault: &str,
    ) -> Result<Ready, String> {
        let source = concat!(include_str!("../../edges/src/edges.metal"), include_str!("layers.metal"));
        let source = source.replace("OWN", "1").replace("TWINS", if fault == "twins" { "1" } else { "0" });
        let options = MTLCompileOptions::new();
        options.setMathMode(MTLMathMode::Safe);
        let library = self.device.newLibraryWithSource_options_error(&NSString::from_str(&source), Some(&options)).map_err(|e| e.to_string())?;
        let pipeline = |vertex: &str, fragment: &str, layered: bool| {
            let plan = MTLRenderPipelineDescriptor::new();
            plan.setVertexFunction(library.newFunctionWithName(&NSString::from_str(vertex)).as_deref());
            plan.setFragmentFunction(library.newFunctionWithName(&NSString::from_str(fragment)).as_deref());
            // SAFETY: a pipeline has 8 of these.
            let color = unsafe { plan.colorAttachments().objectAtIndexedSubscript(0) };
            color.setPixelFormat(if layered { MTLPixelFormat::RG32Uint } else { MTLPixelFormat::R32Float });
            if layered {
                plan.setDepthAttachmentPixelFormat(MTLPixelFormat::Depth32Float);
            }
            if fragment == "one" {
                color.setBlendingEnabled(true);
                color.setDestinationRGBBlendFactor(MTLBlendFactor::One);
            }
            self.device.newRenderPipelineStateWithDescriptor_error(&plan).map_err(|e| e.to_string())
        };
        let order = |compare| {
            let kind = MTLDepthStencilDescriptor::new();
            kind.setDepthCompareFunction(compare);
            kind.setDepthWriteEnabled(true);
            self.device.newDepthStencilStateWithDescriptor(&kind).ok_or("no depth on the GPU".to_string())
        };
        let [solid, clear] = pieces;
        Ok(Ready {
            solid: pipeline("corner", "pixel", true)?,
            layer: pipeline("corner", "layer", true)?,
            one: pipeline("corner", "one", false)?,
            most: pipeline("everywhere", "most", false)?,
            nearest: order(MTLCompareFunction::Greater)?,
            farthest: order(if fault == "twins" { MTLCompareFunction::Less } else { MTLCompareFunction::LessEqual })?,
            buffers: [
                self.buffer(faces)?,
                self.buffer(cuts)?,
                self.buffer(alphas)?,
                self.buffer(&[&solid.0[..], &clear.0].concat())?,
                self.buffer(&[&solid.1[..], &clear.1].concat())?,
            ],
            corners: [solid.0.len(), clear.0.len()],
            size,
            pictures: (0..turns + 1).map(|_| self.picture(MTLPixelFormat::RG32Uint, size, Some(8))).collect::<Result<_, _>>()?,
            counts: self.picture(MTLPixelFormat::R32Float, size, Some(4))?,
            top: self.room(4)?,
            depth: self.picture(MTLPixelFormat::Depth32Float, size, None)?.0,
        })
    }
}


