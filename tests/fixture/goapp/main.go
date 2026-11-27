package main

import (
	"fmt"

	"example.com/goapp/store"
)

func main() {
	fmt.Println(store.Get(store.DefaultKey))
}
