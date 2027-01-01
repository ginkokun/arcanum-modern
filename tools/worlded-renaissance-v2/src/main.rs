#![cfg_attr(windows, windows_subsystem = "windows")]

fn main() {
    if worlded_renaissance_v2::commands_api::run() {
        return;
    }
    worlded_renaissance_v2::run();
}
