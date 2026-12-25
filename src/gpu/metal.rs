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

    /// Fills some triangles, each with three corners. `tile` goes to the shader as the first buffer and `buffers` after it. The first piece of a
    /// tile starts with an empty one. If `smaller` is true, the smaller depth is in front.
    pub fn fill<T: Copy>(&self, to: &mut Target, tile: &T, buffers: &[&Buffer], triangles: Range<usize>, first: bool, smaller: bool) -> Result<(), String> {
        self.work(|work| {
            let pass = MTLRenderPassDescriptor::renderPassDescriptor();
            let load = if first { MTLLoadAction::Clear } else { MTLLoadAction::Load };
            // SAFETY: a pass has 8 of these.
            let color = unsafe { pass.colorAttachments().objectAtIndexedSubscript(0) };
            color.setTexture(Some(&to.seen));
            color.setLoadAction(load);
            color.setClearColor(MTLClearColor { red: 0.0, green: 0.0, blue: 0.0, alpha: 0.0 });
            color.setStoreAction(MTLStoreAction::Store);
            let depth = pass.depthAttachment();
            depth.setTexture(Some(&to.depth));
            depth.setLoadAction(load);
            depth.setClearDepth(if smaller { 1.0 } else { 0.0 });
            depth.setStoreAction(MTLStoreAction::Store);
            let encoder = work.renderCommandEncoderWithDescriptor(&pass).ok_or("the GPU takes no work")?;
            encoder.setRenderPipelineState(&self.fill);
            encoder.setDepthStencilState(Some(&self.keep[usize::from(smaller)]));
            // SAFETY: the bytes are copied at once. pack.rs writes the buffers as the shader reads them, and they live longer than the work.
            unsafe {
                encoder.setVertexBytes_length_atIndex(NonNull::from(tile).cast(), size_of::<T>(), 0);
                encoder.setFragmentBytes_length_atIndex(NonNull::from(tile).cast(), size_of::<T>(), 0);
                for (i, buffer) in buffers.iter().enumerate() {
                    encoder.setVertexBuffer_offset_atIndex(Some(buffer), 0, i + 1);
                    encoder.setFragmentBuffer_offset_atIndex(Some(buffer), 0, i + 1);
                }
                if !triangles.is_empty() {
                    encoder.drawPrimitives_vertexStart_vertexCount(MTLPrimitiveType::Triangle, triangles.start * 3, triangles.len() * 3);
                }
            }
            encoder.endEncoding();
            Ok(())
        })
    }

    /// Works out the terms of so many columns and rows. After `buffers` the shader gets the hits, the terms and the marks.
    pub fn terms<T: Copy>(&self, to: &mut Target, tile: &T, buffers: &[&Buffer], [width, height]: [usize; 2]) -> Result<(), String> {
        self.work(|work| {
            let encoder = work.computeCommandEncoder().ok_or("the GPU takes no work")?;
            encoder.setComputePipelineState(&self.terms);
            // SAFETY: as in `fill`.
            unsafe {
                encoder.setBytes_length_atIndex(NonNull::from(tile).cast(), size_of::<T>(), 0);
                for (i, buffer) in buffers.iter().copied().chain([&to.hits, &to.terms, &to.marks]).enumerate() {
                    encoder.setBuffer_offset_atIndex(Some(buffer), 0, i + 1);
                }
            }
            encoder.dispatchThreads_threadsPerThreadgroup(MTLSize { width, height, depth: 1 }, MTLSize { width: 16, height: 16, depth: 1 });
            encoder.endEncoding();
            Ok(())
        })
    }

    /// Does one piece of work and waits for it.
    fn work(&self, encode: impl FnOnce(&Commands) -> Result<(), String>) -> Result<(), String> {
        autoreleasepool(|_| {
            let work = self.queue.commandBuffer().ok_or("the GPU takes no work")?;
            encode(&work)?;
            let last = work.blitCommandEncoder().ok_or("the GPU takes no work")?;
            last.fillBuffer_range_value(&self.done, NSRange { location: 0, length: 4 }, 1);
            last.endEncoding();
            let done = self.done.contents().cast::<u32>();
            // SAFETY: the buffer has room for it, and all work before this has ended.
            unsafe { done.write_volatile(0) };
            if crate::fault("gpu_ignored") {
                return Ok(());
            }
            work.commit();
            work.waitUntilCompleted();
            if work.status() != MTLCommandBufferStatus::Completed {
                return Err(work.error().map_or("the GPU did not finish".into(), |e| format!("the GPU did not finish: {}", e.localizedDescription())));
            }
            // SAFETY: as above.
            if unsafe { done.read_volatile() } != 0x0101_0101 { Err("the GPU says it is done, and it is not".into()) } else { Ok(()) }
        })
    }
}

/// Never empty, since Metal has no empty buffers.
fn room(device: &ProtocolObject<dyn MTLDevice>, bytes: usize) -> Result<Buffer, String> {
    device.newBufferWithLength_options(bytes.max(16), MTLResourceOptions::StorageModeShared).ok_or(format!("no room for {bytes} bytes on the GPU"))
}
