mod net;
mod util;
use crate::net::client::fetch;

fn main() {
    fetch();
    net::ping();
}
