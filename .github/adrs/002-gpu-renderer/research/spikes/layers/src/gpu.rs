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

/// A place in the whole picture, as numbers for the shader: `Tile` in edges.metal.
pub fn place(from: [usize; 2], whole: [usize; 2], size: [usize; 2], depths: [f32; 2]) -> [f32; 8] {
    let ([x, y], [wide, high], [w, h]) = (from.map(|n| n as f64), whole.map(|n| n as f64), size.map(|n| n as f64));
    let [a, b, c, d] = [wide / w, high / h, (wide - 2.0 * x - w) / w, (h - high + 2.0 * y) / h].map(|n| n as f32);
    [x as f32, y as f32, depths[0], depths[1], a, b, c, d]
}

/// What a pass draws: the pipeline with the order in depth, the depth where nothing is, and which corners.
type What<'a> = (&'a Pipeline, Option<(&'a Order, f64)>, [usize; 2]);

impl Gpu {
    fn pass(&self, work: &Work, ready: &Ready, tile: &[f32; 8], what: What, to: &Picture, empty: u32, below: Option<&Picture>) -> Result<(), String> {
        let (pipeline, order, [first, count]) = what;
        let pass = MTLRenderPassDescriptor::renderPassDescriptor();
        // SAFETY: a pass has 8 of these.
        let color = unsafe { pass.colorAttachments().objectAtIndexedSubscript(0) };
        color.setTexture(Some(to));
        color.setLoadAction(MTLLoadAction::Clear);
        color.setClearColor(MTLClearColor { red: 0.0, green: empty as f64, blue: 0.0, alpha: 0.0 });
        color.setStoreAction(MTLStoreAction::Store);
        if let Some((_, farthest)) = order {
            let depth = pass.depthAttachment();
            depth.setTexture(Some(&ready.depth));
            depth.setLoadAction(MTLLoadAction::Clear);
            depth.setClearDepth(farthest);
            depth.setStoreAction(MTLStoreAction::DontCare);
        }
        let encoder = work.renderCommandEncoderWithDescriptor(&pass).ok_or("the GPU takes no work")?;
        encoder.setRenderPipelineState(pipeline);
        encoder.setDepthStencilState(order.map(|o| &**o.0));
        let [faces, cuts, alphas, corners, numbers] = &ready.buffers;
        // SAFETY: the shader reads the corners that are asked for, and of the others only what these name. `ready` keeps all of them.
        unsafe {
            encoder.setVertexBuffer_offset_atIndex(Some(corners), 0, 0);
            encoder.setVertexBuffer_offset_atIndex(Some(numbers), 0, 1);
            encoder.setVertexBytes_length_atIndex(NonNull::from(tile).cast(), 32, 2);
            encoder.setFragmentBuffer_offset_atIndex(Some(faces), 0, 0);
            encoder.setFragmentBytes_length_atIndex(NonNull::from(tile).cast(), 32, 1);
            encoder.setFragmentBuffer_offset_atIndex(Some(cuts), 0, 2);
            encoder.setFragmentBuffer_offset_atIndex(Some(alphas), 0, 3);
            encoder.setFragmentTexture_atIndex(below.map(|p| &**p), 0);
            if count > 0 {
                encoder.drawPrimitives_vertexStart_vertexCount(MTLPrimitiveType::Triangle, first, count);
            }
            if order.is_none() {
                encoder.setRenderPipelineState(&ready.most);
                encoder.setFragmentBuffer_offset_atIndex(Some(&ready.top), 0, 0);
                encoder.drawPrimitives_vertexStart_vertexCount(MTLPrimitiveType::Triangle, 0, 3);
            }
        }
        encoder.endEncoding();
        Ok(())
    }

    fn work(&self) -> Result<Work, String> {
        Ok(self.queue.commandBuffer().ok_or("the GPU takes no work")?)
    }

    /// Waits for a piece of work. Gives the seconds that the GPU was at it.
    fn done(&self, work: &Work, spent: &mut Spent) -> Result<f64, String> {
        work.commit();
        work.waitUntilCompleted();
        if work.status() != MTLCommandBufferStatus::Completed {
            return Err(work.error().map_or("the GPU did not finish".into(), |e| format!("the GPU did not finish: {e}")));
        }
        // SAFETY: both give a double and change nothing.
        let (start, end): (f64, f64) = unsafe { (msg_send![&**work, GPUStartTime], msg_send![&**work, GPUEndTime]) };
        spent.longest = spent.longest.max(end - start);
        Ok(end - start)
    }

    /// Draws a tile, and gives `each` first the solid triangles and then the see-through ones in front, the farthest layer first.
    pub fn draw(&self, ready: &Ready, tile: &[f32; 8], fault: &str, spent: &mut Spent, mut each: Option<&mut dyn FnMut(&[[u32; 2]])>) -> Result<(), String> {
        autoreleasepool(|_| {
            let (pictures, reads) = (&ready.pictures, each.is_some());
            let mut give = |number: usize| {
                if let Some(each) = &mut each {
                    // SAFETY: the GPU is done with it, and the buffer has this many.
                    each(unsafe { std::slice::from_raw_parts(pictures[number].1.contents().as_ptr().cast(), row(ready.size[0], 8) / 8 * ready.size[1]) });
                }
            };
            let [solid, clear] = ready.corners;
            let work = self.work()?;
            self.pass(&work, ready, tile, (&ready.solid, Some((&ready.nearest, 0.0)), [0, solid]), &pictures[0].0, NOTHING, None)?;
            spent.solid += self.done(&work, spent)?;
            give(0);
            if clear == 0 {
                return Ok(());
            }
            let work = self.work()?;
            if fault == "behind" {
                self.pass(&work, ready, tile, (&ready.solid, Some((&ready.nearest, 0.0)), [0, 0]), &pictures[0].0, NOTHING, None)?;
            }
            let top = ready.top.contents().cast::<u32>();
            // SAFETY: the buffer has room for this number, and the GPU is not at work.
            unsafe { top.write(0) };
            self.pass(&work, ready, tile, (&ready.one, None, [solid, clear]), &ready.counts.0, 0, Some(&pictures[0].0))?;
            spent.count += self.done(&work, spent)?;
            // SAFETY: as above.
            let most = (unsafe { top.read() } as usize).saturating_sub((fault == "last") as usize);
            spent.most = spent.most.max(most);

            let (turns, mut below, mut next, mut some) = (pictures.len() - 1, 0, 0, if fault == "swapped" { 2 } else { 1 });
            while next < most {
                let work = self.work()?;
                let here = next..(next + some).min(most);
                for k in here.clone() {
                    let to = 1 + k % turns;
                    self.pass(&work, ready, tile, (&ready.layer, Some((&ready.farthest, 1.0)), [solid, clear]), &pictures[to].0, FINISHED, Some(&pictures[below].0))?;
                    below = to;
                }
                let time = self.done(&work, spent)?;
                spent.layers += time;
                for k in here.clone() {
                    match fault {
                        "dropped" if k == 0 => {}
                        "swapped" if k ^ 1 >= here.start && k ^ 1 < here.end => give(1 + (k ^ 1) % turns),
                        _ => give(1 + k % turns),
                    }
                }
                next = here.end;
                // As many as fit, and no more than are kept for who reads them.
                some = ((PIECE / time * here.len() as f64) as usize).clamp(1, if reads { turns } else { 64 });
            }
            Ok(())
        })
    }

    /// How many see-through triangles are in front at each sample, counted apart from the layers.
    pub fn counts<'a>(&self, ready: &'a Ready) -> &'a [f32] {
        // SAFETY: `draw` has waited for the GPU, and the buffer has this many.
        unsafe { std::slice::from_raw_parts(ready.counts.1.contents().as_ptr().cast(), row(ready.size[0], 4) / 4 * ready.size[1]) }
    }
}

/// Rows of a picture in shared memory memory start at a multiple of 256 bytes.
fn row(width: usize, bytes: usize) -> usize {
    (width * bytes).next_multiple_of(256)
}
