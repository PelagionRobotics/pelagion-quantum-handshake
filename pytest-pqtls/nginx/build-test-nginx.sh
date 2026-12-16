#!/bin/sh
# Build a test NGINX linked statically to OpenSSL 3.5 into a new, empty PREFIX. Every download
# is checked against the SHA-256 below. Sources and build trees are deleted afterwards, leaving
# PREFIX/sbin/nginx and the matching PREFIX/openssl/bin/openssl. Usage: build-test-nginx.sh PREFIX
set -eu
OPENSSL=3.5.9 OPENSSL_SHA256=603f5602e2eef00d77fbd429d34dcd5822bb301757a1bc9cdb24c670f1eb859a
NGINX=1.30.8 NGINX_SHA256=f867314ada32e717b949930859656c48a72dc6657aec598db58af2f98a40e1c1
PCRE2=10.49 PCRE2_SHA256=929f0b20e62879252a15886b06c89f1edef61a363cbd5826fb041080a5e557ae

prefix=${1:?usage: build-test-nginx.sh PREFIX}
case $prefix in /*) ;; *) echo "PREFIX must be an absolute path" >&2; exit 2;; esac
if [ -e "$prefix" ] && [ -n "$(ls -A "$prefix")" ]; then
  echo "PREFIX must be new or empty: $prefix" >&2; exit 2
fi
mkdir -p "$prefix"
# The build tree sits next to PREFIX, so nothing is written elsewhere.
work=$(mktemp -d "$prefix.build.XXXXXX")
trap 'status=$?; rm -rf "$work"; if [ "$status" -ne 0 ]; then rm -rf "$prefix"; fi' EXIT
trap 'exit 1' HUP INT TERM

fetch() {
  name=${1##*/}
  curl -fsSL --proto '=https' --tlsv1.2 --retry 3 -o "$work/$name" "$1"
  echo "$2  $work/$name" | sha256sum -c -
  tar -xzf "$work/$name" -C "$work"
  rm "$work/$name"
}
fetch "https://github.com/openssl/openssl/releases/download/openssl-$OPENSSL/openssl-$OPENSSL.tar.gz" "$OPENSSL_SHA256"
fetch "https://nginx.org/download/nginx-$NGINX.tar.gz" "$NGINX_SHA256"
fetch "https://github.com/PCRE2Project/pcre2/releases/download/pcre2-$PCRE2/pcre2-$PCRE2.tar.gz" "$PCRE2_SHA256"

jobs=$(nproc)
ssl=$prefix/openssl
(cd "$work/openssl-$OPENSSL" &&
  ./Configure --prefix="$ssl" --openssldir="$ssl/ssl" --libdir=lib no-shared no-tests no-docs >/dev/null &&
  make -s -j"$jobs" >/dev/null && make -s install_sw install_ssldirs >/dev/null)
# The test configuration uses "return", which needs the rewrite module and so PCRE.
(cd "$work/nginx-$NGINX" &&
  ./configure --prefix="$prefix" --with-http_ssl_module --with-pcre="$work/pcre2-$PCRE2" \
    --without-http_gzip_module --with-cc-opt="-I$ssl/include" --with-ld-opt="-L$ssl/lib" >/dev/null &&
  make -s -j"$jobs" >/dev/null && make -s install >/dev/null)
echo "peak: $(du -sh "$work" | cut -f1) build tree, $(du -sh "$prefix" | cut -f1) installed"
rm -rf "$ssl/include" "$ssl/lib"

if ldd "$prefix/sbin/nginx" | grep -E 'libssl|libcrypto|libpcre'; then
  echo "NGINX is linked to a shared OpenSSL or PCRE" >&2; exit 1
fi
"$prefix/sbin/nginx" -V 2>&1 | grep -F "built with OpenSSL $OPENSSL"
"$ssl/bin/openssl" version | grep -F "OpenSSL $OPENSSL"
echo "final: $(du -sh "$prefix" | cut -f1) in $prefix"
