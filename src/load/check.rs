//! What is wrong with a file, by the names and places of the Khronos validator.

use super::open::{File, Issue, Opened, list, open};
use super::schema::walk;
use std::path::Path;

pub fn check(path: &Path) -> Opened {
    let mut out = open(path);
    if let Some(file) = &out.file {
        walk(&file.json, &mut out.errors);
        numbers(file, &mut out.errors);
    }
    out
}

/// Every float is finite, and `min` and `max` are what the elements really reach.
fn numbers(file: &File, errors: &mut Vec<Issue>) {
    for (i, accessor) in list(&file.json, "accessors").iter().enumerate() {
        // Without data all is zero, and the validator does not hold that against `min` and `max`.
        if accessor.get("bufferView").is_none() && accessor.get("sparse").is_none() {
            continue;
        }
        let Some(elements) = file.elements(i) else { continue };
        let at = format!("/accessors/{i}");
        for (k, value) in elements.raw().enumerate().filter(|(_, v)| !v.is_finite()) {
            errors.push(Issue::new("ACCESSOR_INVALID_FLOAT", &at, format!("Number {k} is {value}.")));
        }
        for (name, mismatch, outside, sign) in
            [("min", "ACCESSOR_MIN_MISMATCH", "ACCESSOR_ELEMENT_OUT_OF_MIN_BOUND", 1.0), ("max", "ACCESSOR_MAX_MISMATCH", "ACCESSOR_ELEMENT_OUT_OF_MAX_BOUND", -1.0)]
        {
            let declared = list(accessor, name);
            if elements.count == 0 || declared.len() != elements.width {
                continue;
            }
            // Both ends are looked for as the smallest number, the largest one with its sign turned.
            let mut found = vec![(f64::INFINITY, 0); elements.width];
            let limits: Vec<f64> = declared.iter().map(|v| v.as_f64().unwrap_or(f64::NAN)).map(|v| if elements.component == 5126 { v as f32 as f64 } else { v }).collect();
            for (k, value) in elements.raw().enumerate() {
                let c = k % elements.width;
                found[c].0 = found[c].0.min(value * sign);
                found[c].1 += (value * sign < limits[c] * sign) as usize;
            }
            for (c, (reached, beyond)) in found.into_iter().enumerate() {
                let (limit, reached, at) = (limits[c], reached * sign, format!("{at}/{name}/{c}"));
                if !limit.is_nan() && limit != reached {
                    errors.push(Issue::new(mismatch, &at, format!("The declared {name} is {limit} and the real one {reached}.")));
                }
                if beyond > 0 {
                    errors.push(Issue::new(outside, &at, format!("{beyond} elements are beyond the declared {name}, {limit}.")));
                }
            }
        }
    }
}
