//! Every call to Metal, and the only unsafe code. It knows nothing of scenes: buffers go in by their place in a list, and numbers come out.
#![allow(unsafe_code)]

use objc2::rc::{Retained, autoreleasepool};
use objc2::runtime::ProtocolObject;
use objc2_foundation::{NSRange, NSString};
use objc2_metal::*;
use std::ops::Range;
use std::ptr::NonNull;

// Metal gives a program without a window no device unless this is linked.
#[link(name = "CoreGraphics", kind = "framework")]
unsafe extern "C" {}

pub type Buffer = Retained<ProtocolObject<dyn MTLBuffer>>;
type Texture = Retained<ProtocolObject<dyn MTLTexture>>;
type Commands = ProtocolObject<dyn MTLCommandBuffer>;

pub struct Metal {
    device: Retained<ProtocolObject<dyn MTLDevice>>,
    queue: Retained<ProtocolObject<dyn MTLCommandQueue>>,
    fill: Retained<ProtocolObject<dyn MTLRenderPipelineState>>,
    terms: Retained<ProtocolObject<dyn MTLComputePipelineState>>,
    /// Which depth stays: the larger, or the smaller. Of two that are equal the first.
    keep: [Retained<ProtocolObject<dyn MTLDepthStencilState>>; 2],
    /// A number that only finished work writes.
    done: Buffer,
}

/// What a tile is drawn into. Its numbers are in memory that both can reach, so nothing is copied.
pub struct Target {
    seen: Texture,
    depth: Texture,
    hits: Buffer,
    terms: Buffer,
    marks: Buffer,
    /// Samples in a row, some of which may lie beyond the tile.
    pub row: usize,
}

impl Target {
    /// Two numbers for each sample, row by row.
    pub fn hits(&self) -> &[u32] {
        numbers(&self.hits)
    }

    /// Three for each sample.
    pub fn terms(&self) -> &[u32] {
        numbers(&self.terms)
    }

    pub fn marks(&self) -> &[u32] {
        numbers(&self.marks)
    }
}

/// What the GPU wrote. It works on a `Target` only while somebody holds that one alone, and never longer than the call.
fn numbers(buffer: &Buffer) -> &[u32] {
    // SAFETY: a buffer starts at a page, has so many bytes, and all bits are good numbers.
    unsafe { std::slice::from_raw_parts(buffer.contents().as_ptr().cast(), buffer.length() / 4) }
}

impl Metal {
    /// `source` has the functions corner, fill and terms.
    pub fn new(source: &str) -> Result<Metal, String> {
        let device = MTLCreateSystemDefaultDevice().ok_or("there is no GPU that Metal can use")?;
        let options = MTLCompileOptions::new();
        options.setMathMode(MTLMathMode::Relaxed);
        options.setMathFloatingPointFunctions(MTLMathFloatingPointFunctions::Precise);
        let library = device.newLibraryWithSource_options_error(&NSString::from_str(source), Some(&options)).map_err(|e| format!("the GPU cannot compile the shader: {e}"))?;
        let function = |name| library.newFunctionWithName(&NSString::from_str(name)).ok_or(format!("the shader has no {name}"));
        let plan = MTLRenderPipelineDescriptor::new();
        plan.setVertexFunction(Some(&*function("corner")?));
        plan.setFragmentFunction(Some(&*function("fill")?));
        // SAFETY: a pipeline has 8 of these.
        unsafe { plan.colorAttachments().objectAtIndexedSubscript(0) }.setPixelFormat(MTLPixelFormat::RG32Uint);
        plan.setDepthAttachmentPixelFormat(MTLPixelFormat::Depth32Float);
        let second = crate::fault("gpu_twins");
        let keep = |first, last| {
            let kind = MTLDepthStencilDescriptor::new();
            kind.setDepthCompareFunction(if second { last } else { first });
            kind.setDepthWriteEnabled(true);
            device.newDepthStencilStateWithDescriptor(&kind).ok_or("the GPU keeps no depth")
        };
        Ok(Metal {
            fill: device.newRenderPipelineStateWithDescriptor_error(&plan).map_err(|e| e.to_string())?,
            terms: device.newComputePipelineStateWithFunction_error(&*function("terms")?).map_err(|e| e.to_string())?,
            keep: [keep(MTLCompareFunction::Greater, MTLCompareFunction::GreaterEqual)?, keep(MTLCompareFunction::Less, MTLCompareFunction::LessEqual)?],
            queue: device.newCommandQueue().ok_or("the GPU takes no work")?,
            done: room(&device, 4)?,
            device,
        })
    }

    /// A copy of the data that the GPU can read.
    pub fn buffer<T: Copy>(&self, data: &[T]) -> Result<Buffer, String> {
        let out = room(&self.device, size_of_val(data))?;
        // SAFETY: the buffer is new, so nobody else knows it, and it is at least as long as the data.
        unsafe { std::ptr::copy_nonoverlapping(data.as_ptr(), out.contents().as_ptr().cast(), data.len()) };
        Ok(out)
    }

    /// `terms` says whether there is room for them, and `marks` how many there are.
    pub fn target(&self, [width, height]: [usize; 2], terms: bool, marks: usize) -> Result<Target, String> {
        // Rows of a texture in a buffer start at a multiple of 256 bytes.
        let row = (width * 8).next_multiple_of(256);
        let hits = room(&self.device, row * height)?;
        let kind = |format, mode| {
            // SAFETY: Metal gives no texture for a size that it does not take.
            let kind = unsafe { MTLTextureDescriptor::texture2DDescriptorWithPixelFormat_width_height_mipmapped(format, width, height, false) };
            kind.setUsage(MTLTextureUsage::RenderTarget);
            kind.setStorageMode(mode);
            kind
        };
        let none = || format!("no room for a picture of {width}x{height} on the GPU");
        Ok(Target {
            seen: hits.newTextureWithDescriptor_offset_bytesPerRow(&kind(MTLPixelFormat::RG32Uint, MTLStorageMode::Shared), 0, row).ok_or_else(none)?,
            depth: self.device.newTextureWithDescriptor(&kind(MTLPixelFormat::Depth32Float, MTLStorageMode::Private)).ok_or_else(none)?,
            terms: room(&self.device, if terms { row / 8 * height * 12 } else { 0 })?,
            marks: self.buffer(&vec![0u32; marks])?,
            hits,
            row: row / 8,
        })
    }
}

/// Never empty, since Metal has no empty buffers.
fn room(device: &ProtocolObject<dyn MTLDevice>, bytes: usize) -> Result<Buffer, String> {
    device.newBufferWithLength_options(bytes.max(16), MTLResourceOptions::StorageModeShared).ok_or(format!("no room for {bytes} bytes on the GPU"))
}
