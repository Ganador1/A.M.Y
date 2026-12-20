FROM ubuntu@sha256:b17516cd982bf06bdd5d5600253d12a8de017b9eb831cc052b532a0363d294f9 AS lean-base

ARG LEAN_VERSION=4.32.1
ARG LEAN_ARCHIVE_SHA256=99b51cb2ba2ae402c03185f2ca656e82b6c37d28ca99f3b07a1c2d04b58a039a
ARG MATHLIB_COMMIT=520045ab14e26149ee970e2e617ca04b09bde5d6

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        ca-certificates \
        curl \
        git \
        libgmp10 \
        zstd \
    && rm -rf /var/lib/apt/lists/*

RUN curl --fail --location --retry 3 \
        "https://github.com/leanprover/lean4/releases/download/v${LEAN_VERSION}/lean-${LEAN_VERSION}-linux_aarch64.tar.zst" \
        --output /tmp/lean.tar.zst \
    && echo "${LEAN_ARCHIVE_SHA256}  /tmp/lean.tar.zst" | sha256sum --check \
    && mkdir /opt/lean \
    && tar --use-compress-program=unzstd --strip-components=1 \
        -xf /tmp/lean.tar.zst -C /opt/lean \
    && rm /tmp/lean.tar.zst

ENV PATH="/opt/lean/bin:${PATH}"

FROM lean-base AS core

LABEL org.opencontainers.image.title="A.M.Y. reproducible Lean verifier (core)" \
      org.opencontainers.image.version="4.32.1" \
      amy.lean.version="4.32.1"

WORKDIR /work

FROM lean-base AS mathlib

RUN git clone --filter=blob:none --no-checkout \
        https://github.com/leanprover-community/mathlib4.git /opt/mathlib \
    && git -C /opt/mathlib checkout "${MATHLIB_COMMIT}" \
    && test "$(git -C /opt/mathlib rev-parse HEAD)" = "${MATHLIB_COMMIT}"

WORKDIR /opt/mathlib
# Fetch only the dependency closure needed by the initial number-theory workspace.
# A full `cache get` expands to thousands of artifacts and is intentionally not the
# default image build.
RUN lake exe cache get \
        Mathlib.Data.Nat.Prime.Basic \
        Mathlib.Data.Nat.ModEq \
        Mathlib.Tactic.NormNum
RUN lean --version && lake --version

LABEL org.opencontainers.image.title="A.M.Y. reproducible Lean/Mathlib verifier" \
      org.opencontainers.image.version="4.32.1" \
      amy.lean.version="4.32.1" \
      amy.mathlib.commit="520045ab14e26149ee970e2e617ca04b09bde5d6"

WORKDIR /work

# The default target is deliberately small. Build `--target mathlib` explicitly
# only when the host has enough Docker storage for the pinned Mathlib cache.
FROM core AS runtime
