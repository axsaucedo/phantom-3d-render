//! How long pictures take from the pose to the pixels, without files and starts: `time SCENE TIMES "size=1920x1080 gpu" ...`.
//! Prints the best of so many times in milliseconds for each group of options. One picture of each comes first and does not count.

use e3d::scene::commands::{Options, picture};
use e3d::scene::world::World;
use std::time::Instant;

fn main() -> Result<(), String> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let [scene, times, groups @ ..] = &args[..] else { return Err("time takes SCENE TIMES OPTIONS...".into()) };
    let (world, times) = (World::open(scene)?, times.parse::<usize>().map_err(|e| e.to_string())?);
    for group in groups {
        let mut options = Options::default();
        for word in group.split_whitespace() {
            match word.split_once('=') {
                Some((name, value)) => options.set("draw", name, value)?,
                None if word == "gpu" => options.gpu = true,
                None => return Err(format!("time does not take {word}")),
            }
        }
        let one = || {
            let start = Instant::now();
            picture(world.tree(), &options).map(|_| start.elapsed().as_secs_f64() * 1e3)
        };
        one()?;
        let all = (0..times).map(|_| one()).collect::<Result<Vec<f64>, _>>()?;
        println!("{:.3}", all.into_iter().fold(f64::INFINITY, f64::min));
    }
    Ok(())
}
