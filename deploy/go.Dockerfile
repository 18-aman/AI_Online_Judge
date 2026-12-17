FROM golang:1.25-bookworm
ENV CGO_ENABLED=0 GOMAXPROCS=2 GOTOOLCHAIN=local GOCACHE=/tmp/cache
# Only trusted standard packages enter the image. Each build gets its own tmpfs copy.
RUN GOCACHE=/opt/stdlib go build -p 2 encoding/json fmt os bufio io strings math sort strconv container/heap slices maps regexp && chmod -R a+rX /opt/stdlib
