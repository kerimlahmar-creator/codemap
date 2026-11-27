package store

// Get returns a normalised value.
func Get(key string) string {
	return normalize(key)
}
