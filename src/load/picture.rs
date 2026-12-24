//! What kind of picture some bytes are, as far as their header tells. Decoding is not done here.

type Kind = Result<Option<&'static str>, (&'static str, &'static str)>;

const SHORT: Kind = Err(("IMAGE_UNEXPECTED_EOS", "The image ends inside its header."));

/// The media type of a PNG, JPEG or WebP file whose header is whole, or what is wrong with it. None for anything else.
pub fn kind(bytes: &[u8]) -> Kind {
    if bytes.len() < 14 {
        Ok(None)
    } else if bytes.starts_with(b"\x89PNG\r\n\x1a\n") {
        png(bytes)
    } else if bytes.starts_with(b"\xff\xd8\xff") {
        jpeg(bytes)
    } else if bytes.starts_with(b"RIFF") && &bytes[8..12] == b"WEBP" {
        if bytes.len() < 25 { SHORT } else { Ok(Some("image/webp")) }
    } else {
        Ok(None)
    }
}

/// The PNG chunks that always have the same length.
const LENGTHS: [(&[u8], usize); 5] = [(b"IHDR", 13), (b"sRGB", 1), (b"gAMA", 4), (b"pHYs", 9), (b"cHRM", 32)];

/// Chunks follow each other, IHDR before the first IDAT.
fn png(bytes: &[u8]) -> Kind {
    let (mut at, mut sized) = (8, false);
    while let Some(head) = bytes.get(at..at + 8) {
        let length = u32::from_be_bytes([head[0], head[1], head[2], head[3]]) as usize;
        match &head[4..] {
            name if LENGTHS.iter().any(|l| l.0 == name && l.1 != length) => return Err(("IMAGE_DATA_INVALID", "A PNG chunk has a wrong length.")),
            b"IDAT" if sized => return Ok(Some("image/png")),
            b"IDAT" => return Err(("IMAGE_DATA_INVALID", "A PNG file has an IHDR chunk before its data.")),
            name => sized |= name == b"IHDR",
        }
        at = at.saturating_add(length).saturating_add(12);
    }
    SHORT
}

/// Segments follow each other up to the one that starts a frame, which has the size.
fn jpeg(bytes: &[u8]) -> Kind {
    let mut at = 2;
    loop {
        // Any number of 0xff stands before a marker. The validator does not mind if there is none.
        while bytes.get(at) == Some(&0xff) {
            at += 1;
        }
        let Some(marker) = bytes.get(at).copied() else { return SHORT };
        if matches!(marker, 0x01 | 0xd0..=0xd9) {
            at += 1;
            continue;
        }
        let Some(length) = bytes.get(at + 1..at + 3).map(|b| u16::from_be_bytes([b[0], b[1]]) as usize) else { return SHORT };
        if length < 2 {
            return Err(("IMAGE_DATA_INVALID", "A JPEG segment has a length below 2."));
        }
        at += 1 + length;
        if matches!(marker, 0xc0..=0xcf) && !matches!(marker, 0xc4 | 0xc8 | 0xcc) {
            // Grey has one component, colour has three. The count is the last byte before the list of them.
            return match bytes.get(at - length + 7) {
                _ if length < 8 => Err(("IMAGE_DATA_INVALID", "The JPEG frame has no room for its size.")),
                _ if at > bytes.len() => SHORT,
                Some(1 | 3) => Ok(Some("image/jpeg")),
                _ => Err(("IMAGE_DATA_INVALID", "The JPEG frame has neither one nor three components.")),
            };
        }
    }
}
