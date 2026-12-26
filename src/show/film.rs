//! A film: the pictures of a scene one after the other, written to an mp4 by ffmpeg.

use super::files::{self, Draft};
use super::stage::Stage;
use std::io::{Read, Write};
use std::path::Path;
use std::process::{Child, Command, Stdio};

/// Writes a film and tells `progress` how many of its frames are done.
pub fn film(mut stage: Stage, to: &Path, mut progress: impl FnMut(usize, usize)) -> Result<usize, String> {
    let (width, height, fps) = (stage.options.width, stage.options.height, stage.options.fps);
    if width % 2 + height % 2 > 0 {
        return Err(format!("both sides of a film have to be even, since players ask for that, and {width}x{height} is not"));
    }
    let count = ((fps * stage.options.seconds).round() as usize).max(1);
    // What is wrong with the scene shows with the first picture, before there is a file.
    let mut picture = stage.picture()?;
    stage.spare(to)?;
    let draft = Draft::new(to)?;
    let mut ffmpeg = ffmpeg(&stage, &draft.path)?;
    let mut into = ffmpeg.stdin.take().expect("it is a pipe");
    let mut done = Ok(());
    for i in 0..count - usize::from(crate::fault("film_short")) {
        if i > 0 && !(crate::fault("film_again") && i == 2) {
            match stage.go(i as f64 / fps).and_then(|()| stage.picture()) {
                Ok(next) => picture = next,
                Err(why) => {
                    done = Err(why);
                    break;
                }
            }
        }
        if into.write_all(&picture).is_err() {
            break; // ffmpeg is gone, and says why below
        }
        progress(i + 1, count);
    }
    drop(into);
    let mut why = String::new();
    ffmpeg.stderr.take().expect("it is a pipe").read_to_string(&mut why).map_err(|e| e.to_string())?;
    let ended = ffmpeg.wait().map_err(|e| e.to_string())?;
    done?;
    if !ended.success() {
        let why = why.trim().replace('\n', ", ").replace(&*draft.path.to_string_lossy(), &to.to_string_lossy());
        return Err(if why.is_empty() {
            format!("ffmpeg cannot write {} and gives no reason, only {ended}", to.display())
        } else {
            format!("ffmpeg cannot write {}: {why}", to.display())
        });
    }
    draft.done()?;
    Ok(count)
}

/// ffmpeg, which takes the pictures from a pipe. The film says that its colours are those of bt709, so a player shows what `draw` shows.
fn ffmpeg(stage: &Stage, to: &Path) -> Result<Child, String> {
    let options = &stage.options;
    let fps = if crate::fault("film_rate") { options.fps + 1.0 } else { options.fps };
    let colours = if crate::fault("film_colours") {
        "format=yuv420p"
    } else {
        "scale=out_color_matrix=bt709:out_range=tv:flags=accurate_rnd+full_chroma_int,format=yuv420p,setparams=range=tv:color_primaries=bt709:color_trc=bt709:colorspace=bt709"
    };
    // A name with a colon would be taken for an address.
    let mut name = std::ffi::OsString::from("file:");
    name.push(to);
    Command::new("ffmpeg")
        .args(["-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", &format!("{}x{}", options.width, options.height)])
        .args(["-framerate", &fps.to_string(), "-i", "pipe:0", "-vf", colours])
        .args(["-c:v", "libx264", "-crf", "14", "-threads", &options.threads.to_string(), "-movflags", "+faststart", "-f", "mp4"])
        .arg(name)
        .stdin(Stdio::piped())
        .stdout(files::watched())
        .stderr(Stdio::piped())
        .spawn()
        .map_err(|e| format!("a film needs ffmpeg, which does not start: {e}"))
}
