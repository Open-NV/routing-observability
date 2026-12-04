FROM ghcr.io/srl-labs/clab:0.83.0@sha256:402d4b75a5217aa3fde1d944f2b14745c83b151556cc41589517885760ead01d AS clab
FROM docker:29.10.1-dind@sha256:788c403e819858c41171119a6fa32ac79431d3ea5b50596a9712a5a7db5a1679
COPY --from=clab /usr/bin/containerlab /usr/local/bin/containerlab
COPY topology.clab.yml /opt/lab/topology.clab.yml
COPY bmp_collect.py /opt/lab/bmp_collect.py
COPY configs /opt/lab/configs
WORKDIR /opt/lab
