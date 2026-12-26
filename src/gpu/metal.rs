//! Every call to Metal, and the only unsafe code. It knows nothing of scenes: buffers go in by their place in a list, and numbers come out.
#![allow(unsafe_code)]

use objc2::rc::{Retained, autoreleasepool};
use objc2::runtime::ProtocolObject;
use objc2_foundation::{NSRange, NSString};
use objc2_metal::MTLCompareFunction as Compare;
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
    /// For the nearest triangle, and for the next layer.
    fill: [Retained<ProtocolObject<dyn MTLRenderPipelineState>>; 2],
    /// What works on a tile that is filled.
    kernels: [Retained<ProtocolObject<dyn MTLComputePipelineState>>; 3],
    /// Which depth stays: the larger, or the smaller. Of two that are equal the first, and in the other two of these the last.
    keep: [Retained<ProtocolObject<dyn MTLDepthStencilState>>; 4],
    /// A number that only finished work writes.
    done: Buffer,
}

/// What a tile is drawn into. Its numbers are in memory that both can reach, so nothing is copied.
pub struct Target {
    /// Layers take turns with these. Without layers there is only the first.
    seen: Vec<Texture>,
    depth: Texture,
    hits: Vec<Buffer>,
    out: Buffer,
    /// The light of each sample so far, and how many layers are still to come.
    light: Buffer,
    count: Buffer,
    marks: Buffer,
    /// Samples in a row, some of which may lie beyond the tile.
    pub row: usize,
}

impl Target {
    /// Two numbers for each sample, row by row.
    pub fn hits(&self) -> &[u32] {
        numbers(&self.hits[0])
    }

    /// What a kernel wrote.
    pub fn out(&self) -> &[u32] {
        numbers(&self.out)
    }

    pub fn marks(&self) -> &[u32] {
        numbers(&self.marks)
    }

    /// Sets a mark back to 0, while the GPU has no work.
    pub fn clear(&mut self, mark: usize) {
        assert!(mark < self.marks().len());
        // SAFETY: the place is in the buffer, and only who holds this can give the GPU work with it.
        unsafe { self.marks.contents().cast::<u32>().add(mark).write(0) }
    }
}

/// Triangles to fill, three corners each.
pub struct Pass<'a> {
    pub buffers: &'a [&'a Buffer],
    pub triangles: Range<usize>,
    /// Does it start with an empty tile?
    pub first: bool,
    /// Does the smaller depth stay?
    pub smaller: bool,
    /// Is it a layer in front of the other picture of the target? Of two equal depths the last stays then.
    pub layer: bool,
    /// Which picture of the target it fills, and how much of it.
    pub onto: usize,
    pub size: [usize; 2],
}

/// What the GPU wrote. It works on a `Target` only while somebody holds that one alone, and never longer than the call.
fn numbers(buffer: &Buffer) -> &[u32] {
    // SAFETY: a buffer starts at a page, has so many bytes, and all bits are good numbers.
    unsafe { std::slice::from_raw_parts(buffer.contents().as_ptr().cast(), buffer.length() / 4) }
}

impl Metal {
    /// `source` has the functions corner and fill, and the `kernels`.
    pub fn new(source: &str, kernels: [&str; 3]) -> Result<Metal, String> {
        let device = MTLCreateSystemDefaultDevice().ok_or("there is no GPU that Metal can use")?;
        let options = MTLCompileOptions::new();
        options.setMathMode(MTLMathMode::Relaxed);
        options.setMathFloatingPointFunctions(MTLMathFloatingPointFunctions::Precise);
        let library = device.newLibraryWithSource_options_error(&NSString::from_str(source), Some(&options)).map_err(|e| format!("the GPU cannot compile the shader: {e}"))?;
        let function = |name| library.newFunctionWithName(&NSString::from_str(name)).ok_or(format!("the shader has no {name}"));
        let plan = MTLRenderPipelineDescriptor::new();
        plan.setVertexFunction(Some(&*function("corner")?));
        // SAFETY: a pipeline has 8 of these.
        unsafe { plan.colorAttachments().objectAtIndexedSubscript(0) }.setPixelFormat(MTLPixelFormat::RG32Uint);
        plan.setDepthAttachmentPixelFormat(MTLPixelFormat::Depth32Float);
        let fill = |name| {
            plan.setFragmentFunction(Some(&*function(name)?));
            device.newRenderPipelineStateWithDescriptor_error(&plan).map_err(|e| e.to_string())
        };
        let second = crate::fault("gpu_twins");
        let keep = |first, last| {
            let kind = MTLDepthStencilDescriptor::new();
            kind.setDepthCompareFunction(if second { last } else { first });
            kind.setDepthWriteEnabled(true);
            device.newDepthStencilStateWithDescriptor(&kind).ok_or("the GPU keeps no depth")
        };
        let kernel = |name| device.newComputePipelineStateWithFunction_error(&*function(name)?).map_err(|e| e.to_string());
        Ok(Metal {
            fill: [fill("fill")?, fill("layer")?],
            kernels: [kernel(kernels[0])?, kernel(kernels[1])?, kernel(kernels[2])?],
            keep: [
                keep(Compare::Greater, Compare::GreaterEqual)?,
                keep(Compare::Less, Compare::LessEqual)?,
                keep(Compare::GreaterEqual, Compare::Greater)?,
                keep(Compare::LessEqual, Compare::Less)?,
            ],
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

    /// So many numbers that the GPU can read, written by `fill`.
    pub fn words(&self, count: usize, fill: impl FnOnce(&mut [u32])) -> Result<Buffer, String> {
        let out = room(&self.device, count * 4)?;
        // SAFETY: the buffer is new, so nobody else knows it, it starts at a page and is long enough, and all bits are good numbers.
        fill(unsafe { std::slice::from_raw_parts_mut(out.contents().as_ptr().cast(), count) });
        Ok(out)
    }

    /// `out` is how many numbers a kernel writes for each sample at most, and `marks` how many things it may mark. With `layers` there is room for those.
    pub fn target(&self, [width, height]: [usize; 2], out: usize, marks: usize, layers: bool) -> Result<Target, String> {
        // Rows of a texture in a buffer start at a multiple of 256 bytes.
        let row = (width * 8).next_multiple_of(256);
        let hits = (0..=usize::from(layers)).map(|_| room(&self.device, row * height)).collect::<Result<Vec<_>, _>>()?;
        let samples = if layers { row / 8 * height } else { 0 };
        let kind = |format, mode| {
            // SAFETY: Metal gives no texture for a size that it does not take.
            let kind = unsafe { MTLTextureDescriptor::texture2DDescriptorWithPixelFormat_width_height_mipmapped(format, width, height, false) };
            kind.setUsage(MTLTextureUsage::RenderTarget);
            kind.setStorageMode(mode);
            kind
        };
        let none = || format!("no room for a picture of {width}x{height} on the GPU");
        Ok(Target {
            seen: hits
                .iter()
                .map(|h| h.newTextureWithDescriptor_offset_bytesPerRow(&kind(MTLPixelFormat::RG32Uint, MTLStorageMode::Shared), 0, row).ok_or_else(none))
                .collect::<Result<_, _>>()?,
            depth: self.device.newTextureWithDescriptor(&kind(MTLPixelFormat::Depth32Float, MTLStorageMode::Private)).ok_or_else(none)?,
            out: room(&self.device, row / 2 * height * out)?,
            light: room(&self.device, samples * 12)?,
            count: room(&self.device, samples * 4)?,
            marks: self.buffer(&vec![0u32; marks])?,
            hits,
            row: row / 8,
        })
    }

    /// Fills some triangles. `tile` goes to the shader as the first buffer and those of the pass after it. A layer also gets the hits that it lies in
    /// front of, the count of layers, and the marks.
    pub fn fill<T: Copy>(&self, to: &mut Target, tile: &T, pass: Pass) -> Result<(), String> {
        self.work(|work| {
            let Pass { buffers, triangles, first, smaller, layer, onto, size: [width, height] } = pass;
            let pass = MTLRenderPassDescriptor::renderPassDescriptor();
            pass.setRenderTargetWidth(width);
            pass.setRenderTargetHeight(height);
            let load = if first { MTLLoadAction::Clear } else { MTLLoadAction::Load };
            // SAFETY: a pass has 8 of these.
            let color = unsafe { pass.colorAttachments().objectAtIndexedSubscript(0) };
            color.setTexture(Some(&to.seen[onto]));
            color.setLoadAction(load);
            color.setClearColor(MTLClearColor { red: if layer { f64::from(u32::MAX) } else { 0.0 }, green: 0.0, blue: 0.0, alpha: 0.0 });
            color.setStoreAction(MTLStoreAction::Store);
            let depth = pass.depthAttachment();
            depth.setTexture(Some(&to.depth));
            depth.setLoadAction(load);
            depth.setClearDepth(if smaller { 1.0 } else { 0.0 });
            depth.setStoreAction(MTLStoreAction::Store);
            let encoder = work.renderCommandEncoderWithDescriptor(&pass).ok_or("the GPU takes no work")?;
            encoder.setRenderPipelineState(&self.fill[usize::from(layer)]);
            encoder.setDepthStencilState(Some(&self.keep[usize::from(smaller) + 2 * usize::from(layer)]));
            encoder.setViewport(MTLViewport { originX: 0.0, originY: 0.0, width: width as f64, height: height as f64, znear: 0.0, zfar: 1.0 });
            // SAFETY: the bytes are copied at once. pack.rs writes the buffers as the shader reads them, and they live longer than the work.
            unsafe {
                encoder.setVertexBytes_length_atIndex(NonNull::from(tile).cast(), size_of::<T>(), 0);
                encoder.setFragmentBytes_length_atIndex(NonNull::from(tile).cast(), size_of::<T>(), 0);
                for (i, buffer) in buffers.iter().enumerate() {
                    encoder.setVertexBuffer_offset_atIndex(Some(buffer), 0, i + 1);
                    encoder.setFragmentBuffer_offset_atIndex(Some(buffer), 0, i + 1);
                }
                if layer {
                    for (i, buffer) in [&to.hits[1 - onto], &to.count, &to.marks].into_iter().enumerate() {
                        encoder.setFragmentBuffer_offset_atIndex(Some(buffer), 0, buffers.len() + 1 + i);
                    }
                }
                if !triangles.is_empty() {
                    encoder.drawPrimitives_vertexStart_vertexCount(MTLPrimitiveType::Triangle, triangles.start * 3, triangles.len() * 3);
                }
            }
            encoder.endEncoding();
            Ok(())
        })
    }

    /// Runs a kernel for so many columns and rows. After `buffers` it gets the hits of a picture of the target, its place to write, the marks, and what layers need.
    pub fn run<T: Copy>(&self, kernel: usize, to: &mut Target, from: usize, tile: &T, buffers: &[&Buffer], [width, height]: [usize; 2]) -> Result<(), String> {
        self.work(|work| {
            let encoder = work.computeCommandEncoder().ok_or("the GPU takes no work")?;
            encoder.setComputePipelineState(&self.kernels[kernel]);
            // SAFETY: as in `fill`.
            unsafe {
                encoder.setBytes_length_atIndex(NonNull::from(tile).cast(), size_of::<T>(), 0);
                for (i, buffer) in buffers.iter().copied().chain([&to.hits[from], &to.out, &to.marks, &to.light, &to.count]).enumerate() {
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
