FROM ghcr.io/maplibre/martin:2.0.0
COPY martin.yaml /martin.yaml
COPY styles /styles

USER 150:150

CMD ["--config", "/martin.yaml"]
