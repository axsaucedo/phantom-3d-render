//! Every triangle of the scene, in the world: changing shapes, bones and transforms are worked in.

use crate::load::read::{Alpha, Material, Part};
use crate::scene::tree::Tree;
use glam::{DMat3, DMat4, DVec3, Vec3};
use std::sync::Arc;

#[derive(Default)]
pub struct Shapes {
    pub points: Vec<DVec3>,
    /// One for each point, and zero where the file has none. Not of length 1.
    pub normals: Vec<DVec3>,
    /// The same for the direction in which u grows, and on which side of it the top of a picture is: 1 or -1.
    pub tangents: Vec<DVec3>,
    pub hands: Vec<f64>,
    pub triangles: Vec<Triangle>,
    pub parts: Vec<Drawn>,
}

pub struct Triangle {
    /// Counter-clockwise from the front, also where a mirror turned the file's order round.
    pub points: [u32; 3],
    pub part: u32,
}

/// One primitive of one node.
pub struct Drawn {
    pub node: usize,
    pub material: Arc<Material>,
    /// The number of its first point in `Shapes`, and what the file has for each point from there on.
    pub first: u32,
    pub uv: Vec<Vec<[f32; 2]>>,
    pub colors: Vec<[f32; 4]>,
}

/// The most bytes that the shapes of a picture may take together: some 20 million triangles.
const ROOM: usize = 8_000_000_000;

/// Refuses a scene whose shapes take too much memory, before there is any for them. Each node gets its own copy of its mesh, so a small file can ask for any number.
pub fn room(tree: &Tree, gpu: bool) -> Result<(), String> {
    // What a point and a triangle take here and in the renderer, measured as the peak of the whole program. A part takes a little even if it is empty.
    let [point, triangle] = if gpu { [180, 340] } else { [100, 280] };
    let needs = |p: &Part| 200 + p.points.len() * (point + 8 * p.uv.len()) + p.colors.len() * 16 + p.triangles.len() * triangle;
    let mut all = 0;
    for part in tree.nodes.iter().flat_map(|n| &n.mesh).flat_map(|m| &m.parts) {
        all += needs(part);
        // Not all of them are counted, since that alone could take minutes.
        if all > ROOM {
            return Err(format!(
                "the shapes of the scene take more than {} GB of memory to draw: it has too many triangles, or too many nodes with the same mesh",
                ROOM / 1_000_000_000
            ));
        }
    }
    Ok(())
}

impl Shapes {
    pub fn of(tree: &Tree, globals: &[DMat4]) -> Shapes {
        let mut out = Shapes::default();
        let (still, unbound) = (crate::fault("morph"), crate::fault("inverse"));
        for node in tree.order() {
            let from = &tree.nodes[node];
            // Nothing: a mesh with bones is where its bones are, and its own node does not count.
            let above = if crate::fault("own_node") { globals[node] } else { DMat4::IDENTITY };
            for part in from.mesh.iter().flat_map(|m| &m.parts) {
                if matches!(part.material.alpha, Alpha::Mask(cutoff) if part.material.base[3] < cutoff) {
                    continue;
                }
                let first = out.points.len();
                let skin = from.skin.as_ref().filter(|_| !part.bones.is_empty() && !crate::fault("weights"));
                let bones: Vec<DMat4> = skin
                    .map_or(vec![], |s| s.joints.iter().zip(&s.inverse).map(|(j, inverse)| if unbound { above * globals[*j] } else { above * globals[*j] * *inverse }).collect());
                let whole = (globals[node], normals(&globals[node]));
                for i in 0..part.points.len() {
                    let of = |list: &[Vec3]| list.get(i).map_or(DVec3::ZERO, Vec3::as_dvec3);
                    let (mut point, mut normal, mut tangent) = (of(&part.points), of(&part.normals), of(&part.tangents));
                    for (weight, [points, normals, tangents]) in from.weights.iter().zip(&part.shapes).filter(|_| !still) {
                        point += of(points) * *weight;
                        normal += of(normals) * *weight;
                        tangent += of(tangents) * *weight;
                    }
                    let (matrix, turn) = if skin.is_some() {
                        let mut blend = DMat4::ZERO;
                        for (joints, weights) in &part.bones {
                            for k in i * 4..i * 4 + 4 {
                                if let Some(bone) = bones.get(joints[k] as usize) {
                                    blend += *bone * weights[k] as f64;
                                }
                            }
                        }
                        (blend, normals(&blend))
                    } else {
                        whole
                    };
                    // Weights that do not sum up to 1 leave a last row that is not 0, 0, 0, 1. It has no meaning here.
                    out.points.push(matrix.transform_point3(point));
                    out.normals.push(turn * normal);
                    out.tangents.push(matrix.transform_vector3(tangent));
                    // A mirror also turns the picture on the surface round.
                    out.hands.push(part.hands.get(i).map_or(1.0, |h| f64::from(*h)) * matrix.determinant().signum());
                }
                let turned = globals[skin.map_or(node, |s| s.root)].determinant() < 0.0 && !crate::fault("mirror");
                let number = out.parts.len() as u32;
                out.triangles.extend(part.triangles.iter().map(|t| {
                    let [a, b, c] = t.map(|p| p + first as u32);
                    Triangle { points: if turned { [a, c, b] } else { [a, b, c] }, part: number }
                }));
                out.parts.push(Drawn { node, material: part.material.clone(), first: first as u32, uv: part.uv.clone(), colors: part.colors.clone() });
            }
        }
        out
    }
}

/// What turns normals along with points: the inverse of the transpose, up to a length. It is there for a flat scale too.
fn normals(m: &DMat4) -> DMat3 {
    let m = DMat3::from_mat4(*m);
    let sign = if m.determinant() < 0.0 { -1.0 } else { 1.0 };
    DMat3::from_cols(m.y_axis.cross(m.z_axis), m.z_axis.cross(m.x_axis), m.x_axis.cross(m.y_axis)) * sign
}
