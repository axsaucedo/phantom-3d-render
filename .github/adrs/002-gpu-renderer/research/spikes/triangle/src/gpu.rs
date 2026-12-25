//! Everything that talks to Metal, and all the unsafe code.
#![allow(unsafe_code)]

use objc2::rc::{Retained, autoreleasepool};
use objc2::runtime::ProtocolObject;
use objc2_foundation::NSString;
use objc2_metal::*;
use std::ptr::NonNull;
use std::time::Instant;

// Metal gives a program no default device without this.
#[cfg(not(feature = "bare"))]
#[link(name = "CoreGraphics", kind = "framework")]
unsafe extern "C" {}

const SHADER: &str = "
#include <metal_stdlib>
using namespace metal;
struct Corner { float4 at; float4 seen; float4 edge; };
struct Point { float4 at [[position]]; float3 seen; float3 share; };
vertex Point corner(uint i [[vertex_id]], constant Corner *corners [[buffer(0)]]) {
    return { corners[i].at, corners[i].seen.xyz, float3(i == 0, i == 1, i == 2) };
}
fragment float4 pixel(Point p [[stage_in]], constant Corner *c [[buffer(0)]]) {
    if (c[0].seen.w > 0) return float4(length(p.seen), p.share.yz, MARK);
    float3 at = float3(p.at.xy - float2(c[0].edge.w, c[1].edge.w), 1);
    float3 share = float3(dot(c[0].edge.xyz, at), dot(c[1].edge.xyz, at), dot(c[2].edge.xyz, at));
    share /= share.x + share.y + share.z;
    return float4(length(share.x * c[0].seen.xyz + share.y * c[1].seen.xyz + share.z * c[2].seen.xyz), share.yz, MARK);
}
";

pub struct Gpu {
    device: Retained<ProtocolObject<dyn MTLDevice>>,
    queue: Retained<ProtocolObject<dyn MTLCommandQueue>>,
    pipeline: Retained<ProtocolObject<dyn MTLRenderPipelineState>>,
    picture: Option<Retained<ProtocolObject<dyn MTLTexture>>>,
}

impl Gpu {
    pub fn new(mark: &str) -> Result<(Gpu, String), String> {
        let start = Instant::now();
        let device = MTLCreateSystemDefaultDevice().ok_or_else(|| format!("no GPU to draw on; macOS lists {}", MTLCopyAllDevices().len()))?;
        let queue = device.newCommandQueue().ok_or("the GPU gives no queue")?;
        let found = start.elapsed();

        let start = Instant::now();
        let library = device.newLibraryWithSource_options_error(&NSString::from_str(&SHADER.replace("MARK", mark)), None).map_err(|e| e.to_string())?;
        let plan = MTLRenderPipelineDescriptor::new();
        plan.setVertexFunction(library.newFunctionWithName(&NSString::from_str("corner")).as_deref());
        plan.setFragmentFunction(library.newFunctionWithName(&NSString::from_str("pixel")).as_deref());
        // SAFETY: a pipeline has 8 of these.
        unsafe { plan.colorAttachments().objectAtIndexedSubscript(0) }.setPixelFormat(MTLPixelFormat::RGBA32Float);
        let pipeline = device.newRenderPipelineStateWithDescriptor_error(&plan).map_err(|e| e.to_string())?;
        let times = format!(
            "{{\"device\":\"{}\",\"device_ms\":{:.3},\"compile_ms\":{:.3}}}",
            device.name(),
            found.as_secs_f64() * 1e3,
            start.elapsed().as_secs_f64() * 1e3
        );
        Ok((Gpu { device, queue, pipeline, picture: None }, times))
    }

    /// Each corner is its place in the clip space of Metal, its place seen from the eye, and the plane of the edge across from it.
    pub fn draw(&mut self, corners: &[[f32; 12]; 3], width: usize, height: usize, single: bool, fault: &str) {
        autoreleasepool(|_| {
            if !self.picture.as_ref().is_some_and(|p| (p.width(), p.height()) == (width, height)) {
                // SAFETY: only the size is not checked, and a wrong one gives no texture.
                let kind = unsafe {
                    MTLTextureDescriptor::texture2DDescriptorWithPixelFormat_width_height_mipmapped(MTLPixelFormat::RGBA32Float, width, height, false)
                };
                kind.setUsage(MTLTextureUsage::RenderTarget);
                kind.setStorageMode(MTLStorageMode::Shared);
                self.picture = self.device.newTextureWithDescriptor(&kind);
            }
            let pass = MTLRenderPassDescriptor::renderPassDescriptor();
            // SAFETY: a pass has 8 of these.
            let color = unsafe { pass.colorAttachments().objectAtIndexedSubscript(0) };
            color.setTexture(self.picture.as_deref());
            color.setLoadAction(MTLLoadAction::Clear);
            color.setClearColor(MTLClearColor { red: 0.0, green: 0.0, blue: 0.0, alpha: 0.0 });
            color.setStoreAction(MTLStoreAction::Store);
            let commands = self.queue.commandBuffer().unwrap();
            let encoder = commands.renderCommandEncoderWithDescriptor(&pass).unwrap();
            encoder.setRenderPipelineState(&self.pipeline);
            // Metal counts from the top left corner of the picture and samples in the middle of a pixel, as e3d does.
            let aside = if fault == "middle" { 0.5 } else { 0.0 };
            encoder.setViewport(MTLViewport { originX: aside, originY: aside, width: width as f64, height: height as f64, znear: 0.0, zfar: 1.0 });
            encoder.setFrontFacingWinding(if fault == "winding" { MTLWinding::Clockwise } else { MTLWinding::CounterClockwise });
            encoder.setCullMode(if single { MTLCullMode::Back } else { MTLCullMode::None });
            // SAFETY: Metal copies the bytes at once. The shader reads corners 0 to 2 of 12 numbers each, which is what is there.
            unsafe {
                encoder.setVertexBytes_length_atIndex(NonNull::from(corners).cast(), size_of_val(corners), 0);
                encoder.setFragmentBytes_length_atIndex(NonNull::from(corners).cast(), size_of_val(corners), 0);
                encoder.drawPrimitives_vertexStart_vertexCount(MTLPrimitiveType::Triangle, 0, 3);
            }
            encoder.endEncoding();
            commands.commit();
            commands.waitUntilCompleted();
            assert!(commands.status() == MTLCommandBufferStatus::Completed, "{:?}", commands.error());
        })
    }

    /// The last picture. `draw` has waited for the GPU, so nothing writes to it any more.
    pub fn read(&self, width: usize, height: usize) -> Vec<[f32; 4]> {
        let mut out = vec![[0f32; 4]; width * height];
        let all = MTLRegion { origin: MTLOrigin { x: 0, y: 0, z: 0 }, size: MTLSize { width, height, depth: 1 } };
        // SAFETY: `out` has room for all rows, and every bit pattern is a float.
        unsafe { self.picture.as_ref().unwrap().getBytes_bytesPerRow_fromRegion_mipmapLevel(NonNull::from(&mut out[..]).cast(), width * 16, all, 0) };
        out
    }
}
