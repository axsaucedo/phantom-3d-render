//! Everything that talks to Metal, and all the unsafe code.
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

pub struct Gpu {
    device: Retained<ProtocolObject<dyn MTLDevice>>,
    queue: Retained<ProtocolObject<dyn MTLCommandQueue>>,
}

/// How the numbers of the pixels get to the processor.
#[derive(Clone, Copy, PartialEq)]
pub enum Way {
    /// Copied out of the picture by Metal.
    Copied,
    /// Copied into shared memory by the GPU, and read there.
    Blitted,
    /// The GPU draws into shared memory, and it is read there.
    InPlace,
}

/// A place in the whole picture, and what is drawn there: 4 numbers on the depth and the faults that are planted.
pub struct Tile {
    pub from: [usize; 2],
    pub whole: [usize; 2],
    pub depths: [f32; 2],
    pub farther: bool,
    pub later: bool,
    /// Throws the memory of the triangles away before the GPU reads it, so that the work ends in an error.
    pub broken: bool,
}

/// What stays the same between two tiles of a scene.
pub struct Ready {
    pipeline: Retained<ProtocolObject<dyn MTLRenderPipelineState>>,
    order: [Retained<ProtocolObject<dyn MTLDepthStencilState>>; 3],
    buffers: [Buffer; 5],
    corners: usize,
    size: [usize; 2],
    way: Way,
    picture: Picture,
    depth: Picture,
    shared: Buffer,
    row: usize,
}

impl Gpu {
    pub fn new() -> Result<Gpu, String> {
        let device = MTLCreateSystemDefaultDevice().ok_or("no GPU to draw on")?;
        let queue = device.newCommandQueue().ok_or("the GPU gives no queue")?;
        Ok(Gpu { device, queue })
    }

    fn buffer<T: Copy>(&self, values: &[T]) -> Result<Buffer, String> {
        // One spare, since Metal has no empty buffers.
        let length = size_of_val(values).max(16);
        let out = self.device.newBufferWithLength_options(length, MTLResourceOptions::StorageModeShared).ok_or(format!("no room for {length} bytes on the GPU"))?;
        // SAFETY: the buffer is at least as long, is new, and nothing else knows it.
        unsafe { std::ptr::copy_nonoverlapping(values.as_ptr(), out.contents().as_ptr().cast(), values.len()) };
        Ok(out)
    }

    fn texture(&self, format: MTLPixelFormat, [width, height]: [usize; 2], mode: MTLStorageMode, on: Option<(&Buffer, usize)>) -> Result<Picture, String> {
        // SAFETY: only the size is not checked, and it is checked here.
        assert!((1..=16384).contains(&width) && (1..=16384).contains(&height));
        let kind = unsafe { MTLTextureDescriptor::texture2DDescriptorWithPixelFormat_width_height_mipmapped(format, width, height, false) };
        kind.setUsage(MTLTextureUsage::RenderTarget);
        kind.setStorageMode(mode);
        let made = match on {
            Some((buffer, row)) => buffer.newTextureWithDescriptor_offset_bytesPerRow(&kind, 0, row),
            None => self.device.newTextureWithDescriptor(&kind),
        };
        made.ok_or(format!("no room for {width}x{height} on the GPU"))
    }

    pub fn ready(&self, faces: &[[f32; 20]], pieces: &(Vec<[f32; 4]>, Vec<u32>), cuts: &[[u32; 8]], alphas: &[f32], size: [usize; 2], own: bool, way: Way) -> Result<Ready, String> {
        let source = include_str!("edges.metal").replace("OWN", if own { "1" } else { "0" });
        let options = MTLCompileOptions::new();
        options.setMathMode(MTLMathMode::Safe);
        let library = self.device.newLibraryWithSource_options_error(&NSString::from_str(&source), Some(&options)).map_err(|e| e.to_string())?;
        let plan = MTLRenderPipelineDescriptor::new();
        plan.setVertexFunction(library.newFunctionWithName(&NSString::from_str("corner")).as_deref());
        plan.setFragmentFunction(library.newFunctionWithName(&NSString::from_str("pixel")).as_deref());
        // SAFETY: a pipeline has 8 of these.
        unsafe { plan.colorAttachments().objectAtIndexedSubscript(0) }.setPixelFormat(MTLPixelFormat::RG32Uint);
        plan.setDepthAttachmentPixelFormat(MTLPixelFormat::Depth32Float);
        let order = |compare| {
            let kind = MTLDepthStencilDescriptor::new();
            kind.setDepthCompareFunction(compare);
            kind.setDepthWriteEnabled(true);
            self.device.newDepthStencilStateWithDescriptor(&kind).ok_or("no depth on the GPU".to_string())
        };
        // Rows of a picture in shared memory start at a multiple of this.
        let row = (size[0] * 8).next_multiple_of(256);
        let shared = self.device.newBufferWithLength_options(row * size[1], MTLResourceOptions::StorageModeShared).ok_or("no room for the picture")?;
        let mode = if way == Way::Blitted { MTLStorageMode::Private } else { MTLStorageMode::Shared };
        Ok(Ready {
            pipeline: self.device.newRenderPipelineStateWithDescriptor_error(&plan).map_err(|e| e.to_string())?,
            order: [order(MTLCompareFunction::Greater)?, order(MTLCompareFunction::GreaterEqual)?, order(MTLCompareFunction::Less)?],
            buffers: [self.buffer(faces)?, self.buffer(cuts)?, self.buffer(alphas)?, self.buffer(&pieces.0)?, self.buffer(&pieces.1)?],
            corners: pieces.0.len(),
            size,
            way,
            picture: self.texture(MTLPixelFormat::RG32Uint, size, mode, (way == Way::InPlace).then_some((&shared, row)))?,
            // The depth is only needed while a tile is drawn, so it never gets to memory.
            depth: self.texture(MTLPixelFormat::Depth32Float, size, MTLStorageMode::Memoryless, None)?,
            shared,
            row,
        })
    }

}
