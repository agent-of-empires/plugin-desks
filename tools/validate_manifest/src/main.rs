//! Parse aoe-plugin.toml with the host's own manifest crate, and check every capability
//! is one the host knows (the host rejects unknown ones at install).
fn main() {
    let path = std::env::args().nth(1).expect("usage: validate_manifest <aoe-plugin.toml>");
    let text = std::fs::read_to_string(&path).expect("read manifest");
    match aoe_plugin_api::PluginManifest::from_toml_str(&text) {
        Ok(m) => {
            let unknown: Vec<_> = m.capabilities.iter().filter(|c| !c.is_known()).collect();
            if !unknown.is_empty() {
                eprintln!("INVALID: unknown capabilities {unknown:?}");
                std::process::exit(1);
            }
            println!("OK {} api {} ({} capabilities, all known)", m.id, m.api_version, m.capabilities.len());
        }
        Err(e) => {
            eprintln!("INVALID: {e}");
            std::process::exit(1);
        }
    }
}
