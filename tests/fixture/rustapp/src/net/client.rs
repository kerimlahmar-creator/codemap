use std::fmt;

pub fn fetch() {
    crate::util::helper();
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn fetches() {
        fetch();
    }
}
