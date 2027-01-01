//! Pictures and arrays as files.

use std::fs::{self, OpenOptions, Permissions};
use std::io::{PipeWriter, Write};
use std::os::unix::fs::MetadataExt;
use std::path::{Path, PathBuf};
use std::process::{ChildStdin, Command, Stdio};
use std::sync::{LazyLock, Mutex};

pub fn write(path: &Path, bytes: &[u8]) -> Result<(), String> {
    let draft = Draft::new(path)?;
    fs::write(&draft.path, bytes).map_err(|e| format!("cannot write {}: {e}", path.display()))?;
    draft.done()
}

/// Refuses a name that says another kind of file than the one that is written: `ending` is "png" or "mp4". A name without an ending is
/// fine. A picture may also have one that belongs to no picture or film, since numbered and dated names have dots too.
pub fn ending(to: &Path, ending: &str) -> Result<(), String> {
    const OTHERS: [&str; 16] = ["jpg", "jpeg", "webp", "gif", "bmp", "tif", "tiff", "avif", "heic", "exr", "svg", "pdf", "mp4", "mov", "webm", "mkv"];
    let given = to.extension().map(|e| e.to_string_lossy().to_lowercase()).filter(|_| !to.starts_with("/dev"));
    let wrong = given.is_some_and(|given| given != ending && (ending == "mp4" || OTHERS.contains(&given.as_str())));
    if wrong { Err(format!("{} has the ending of another kind of file: give it the ending .{ending}", to.display())) } else { Ok(()) }
}

/// Refuses an output that is one of the files that were read, whatever name or link it goes by: what was in it would be gone.
pub fn spare<'a>(to: &Path, read: impl IntoIterator<Item = &'a PathBuf>) -> Result<(), String> {
    let same = |file: &Path| fs::metadata(file).ok().map(|m| (m.dev(), m.ino()));
    let there = same(to);
    if there.is_some() && read.into_iter().any(|file| same(file) == there) { Err(format!("cannot write {}: it was read for this and would be lost", to.display())) } else { Ok(()) }
}

/// A file on its way. It is written beside its place and gets its name when it is whole, so after a fault there is what was there before.
pub struct Draft {
    /// Where to write.
    pub path: PathBuf,
    /// The place, and what may be done with the file that is there. None for what cannot be replaced, as a pipe or /dev/stdout.
    place: Option<(PathBuf, Option<Permissions>)>,
}

impl Draft {
    pub fn new(to: &Path) -> Result<Draft, String> {
        if to.as_os_str().is_empty() {
            return Err("the name to write to is empty".into());
        }
        let cannot = |e| format!("cannot write {}: {e}", to.display());
        let place = match fs::metadata(to) {
            Ok(there) if there.is_file() => {
                // Only the folder decides whether a file can be replaced. One that is read-only is meant to stay.
                OpenOptions::new().write(true).open(to).map_err(cannot)?;
                Some((fs::canonicalize(to).map_err(cannot)?, Some(there.permissions())))
            }
            Err(e) if e.kind() == std::io::ErrorKind::NotFound && !to.is_symlink() => Some((to.into(), None)),
            _ => None,
        };
        // Standard output is there too, and may be a file.
        let Some(place) = place.filter(|(p, _)| !p.starts_with("/dev") && !to.starts_with("/dev") && !crate::fault("in_place")) else {
            return Ok(Draft { path: to.into(), place: None });
        };
        let draft = Draft { path: place.0.with_file_name(format!(".e3d-{}", std::process::id())), place: Some(place) };
        draft.watch();
        // What an earlier program with this number left goes, and a link that somebody put there is not followed.
        let _ = fs::remove_file(&draft.path);
        OpenOptions::new().write(true).create_new(true).open(&draft.path).map_err(cannot)?;
        Ok(draft)
    }

    /// Gives the file its name.
    pub fn done(mut self) -> Result<(), String> {
        let Some((place, may)) = self.place.take() else { return Ok(()) };
        may.map_or(Ok(()), |may| fs::set_permissions(&self.path, may)).and_then(|()| fs::rename(&self.path, &place)).map_err(|e| {
            let _ = fs::remove_file(&self.path);
            format!("cannot write {}: {e}", place.display())
        })
    }

    /// Tells the watcher which file must not stay.
    fn watch(&self) {
        if let Some(watcher) = &*WATCHER {
            let _ = watcher.0.lock().unwrap().write_all(&[self.path.as_os_str().as_encoded_bytes(), b"\n"].concat());
        }
    }
}

impl Drop for Draft {
    fn drop(&mut self) {
        if self.place.is_some() {
            let _ = fs::remove_file(&self.path);
        }
    }
}

/// A shell that waits until this program is gone, however it ends, and removes the file it was writing. A signal ends a program without a word, and
/// catching one needs unsafe code. The names come one in a line, and only the last can still be there. Mostly it isn't, and then no `rm` is started.
///
/// The second pipe is the standard output of a program that writes the file for us. It ends when that program does, and nothing that comes through it is
/// taken for a name. A shell gets no other pipe than its three without unsafe code, so its own standard output is the end that it reads from.
static WATCHER: LazyLock<Option<(Mutex<ChildStdin>, PipeWriter)>> = LazyLock::new(|| {
    let wait =
        "trap '' INT TERM HUP QUIT; name=; cat <&1 >/dev/null & while IFS= read -r next; do name=$next; done; wait; [ ! -e \"$name\" ] && [ ! -L \"$name\" ] || rm -f -- \"$name\"";
    let (said, says) = std::io::pipe().ok()?;
    let started = Command::new("/bin/sh").args(["-c", wait]).stdin(Stdio::piped()).stdout(said).stderr(Stdio::null()).spawn();
    Some((Mutex::new(started.ok()?.stdin?), says))
});

/// Keeps the watcher waiting for a program that writes the file for us, as its standard output.
pub fn watched() -> Stdio {
    WATCHER.as_ref().and_then(|w| w.1.try_clone().ok()).map_or_else(Stdio::null, Stdio::from)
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
