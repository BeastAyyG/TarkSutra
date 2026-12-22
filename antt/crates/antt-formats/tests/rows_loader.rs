// SPDX-License-Identifier: Apache-2.0

//! The elaborator consumes Rows, not only the complete Interface reader.
//! Exercise the fallible metadata as consumed by the real loader.

use antt_formats::rows::Rows;
use serde_json::json;

#[test]
fn loader_preserves_canonical_parameter_counts() {
    let mut iface = json!({
        "globals": [], "exports": [], "uses": [], "modules": [], "derived": [],
    });
    assert_eq!(Rows::from(&iface).takes, Ok(0));
    iface["takes"] = json!(null);
    assert_eq!(Rows::from(&iface).takes, Ok(0));
    for count in [0, 1, u32::MAX] {
        iface["takes"] = json!(count);
        assert_eq!(Rows::from(&iface).takes, Ok(count));
    }
}

#[test]
fn loader_exposes_malformed_parameter_counts_as_errors() {
    let mut iface = json!({
        "globals": [], "exports": [], "uses": [], "modules": [], "derived": [],
    });
    for invalid in [
        json!(-1),
        json!(1.5),
        json!("1"),
        json!(true),
        json!(u64::from(u32::MAX) + 1),
    ] {
        iface["takes"] = invalid;
        assert!(Rows::from(&iface).takes.is_err());
    }
}
