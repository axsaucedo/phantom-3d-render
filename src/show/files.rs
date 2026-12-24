//! Pictures and arrays as files.

use std::path::Path;

pub fn write(path: &Path, bytes: &[u8]) -> Result<(), String> {
    std::fs::write(path, bytes).map_err(|e| format!("cannot write {}: {e}", path.display()))
}

/// An RGB picture with 8 bits, in sRGB.
pub fn png(path: &Path, width: usize, height: usize, pixels: &[u8]) -> Result<(), String> {
    let mut out = vec![];
    let mut encoder = png::Encoder::new(&mut out, width as u32, height as u32);
    encoder.set_color(png::ColorType::Rgb);
    encoder.set_depth(png::BitDepth::Eight);
    encoder.set_source_srgb(png::SrgbRenderingIntent::Perceptual);
    encoder.write_header().and_then(|mut w| w.write_image_data(pixels)).map_err(|e| format!("cannot make {}: {e}", path.display()))?;
    write(path, &out)
}

/// A numpy file. `kind` is `<f4` or `<i4`, and `shape` what stands in the brackets of a Python tuple.
pub fn npy(path: &Path, kind: &str, shape: &str, data: impl Iterator<Item = [u8; 4]>) -> Result<(), String> {
    let head = format!("{{'descr': '{kind}', 'fortran_order': False, 'shape': ({shape}), }}");
    // The format wants the data to start at a multiple of 64 bytes, after a line end.
    let length = (head.len() + 11).next_multiple_of(64) - 10;
    let mut out = b"\x93NUMPY\x01\x00".to_vec();
    out.extend((length as u16).to_le_bytes());
    out.extend(format!("{head:<0$}\n", length - 1).bytes());
    out.extend(data.flatten());
    write(path, &out)
}
