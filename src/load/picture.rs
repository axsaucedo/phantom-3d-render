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

/// Chunks follow each other: IHDR first, and others up to the first IDAT.
fn png(bytes: &[u8]) -> Kind {
    let mut at = 8;
    while let Some(head) = bytes.get(at..at + 8) {
        let length = u32::from_be_bytes([head[0], head[1], head[2], head[3]]) as usize;
        match (at, &head[4..]) {
            (8, b"IHDR") if length == 13 => {}
            (8, _) => return Err(("IMAGE_DATA_INVALID", "A PNG file starts with an IHDR chunk of 13 bytes.")),
            (_, b"IDAT") => return Ok(Some("image/png")),
            _ => {}
        }
        at = at.saturating_add(length).saturating_add(12);
    }
    SHORT
}

/// Segments follow each other up to the one that starts a frame, which has the size.
fn jpeg(bytes: &[u8]) -> Kind {
    let mut at = 2;
    loop {
        while bytes.get(at) == Some(&0xff) && bytes.get(at + 1) == Some(&0xff) {
            at += 1;
        }
        let Some(marker) = bytes.get(at..at + 2) else { return SHORT };
        if marker[0] != 0xff {
            return Err(("IMAGE_DATA_INVALID", "There is no JPEG marker where one has to be."));
        }
        let marker = marker[1];
        if matches!(marker, 0x01 | 0xd0..=0xd7) {
            at += 2;
            continue;
        }
        if matches!(marker, 0xd9 | 0xda) {
            return Err(("IMAGE_DATA_INVALID", "The JPEG file has no frame before its data."));
        }
        let Some(length) = bytes.get(at + 2..at + 4).map(|b| u16::from_be_bytes([b[0], b[1]]) as usize) else { return SHORT };
        if length < 2 {
            return Err(("IMAGE_DATA_INVALID", "A JPEG segment has a length below 2."));
        }
        at += 2 + length;
        if matches!(marker, 0xc0..=0xcf) && !matches!(marker, 0xc4 | 0xc8 | 0xcc) {
            return if at > bytes.len() { SHORT } else { Ok(Some("image/jpeg")) };
        }
    }
}
