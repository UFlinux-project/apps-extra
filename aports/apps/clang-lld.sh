#!/bin/sh
exec clang -fuse-ld=lld "$@"
