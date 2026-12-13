"""Decode timed video samples and rasterize PDF references."""

import av
import cv2
import numpy as np
import pymupdf


def prepare_frame(frame, crop, masks):
    height, width = frame.shape
    x, y, w, h = crop or (0, 0, width, height)
    for rx, ry, rw, rh in [(x, y, w, h), *masks]:
        if rx < 0 or ry < 0 or rw < 1 or rh < 1 or rx + rw > width or ry + rh > height:
            raise ValueError(f"Rectangle {(rx, ry, rw, rh)} is outside the {width}×{height} video frame.")
    shape = (160, max(16, round(160 * h / w))) if w >= h else (max(16, round(160 * w / h)), 160)
    visible = np.ones((h, w), np.uint8)
    for rx, ry, rw, rh in masks:
        left, top = max(rx, x) - x, max(ry, y) - y
        right, bottom = min(rx + rw, x + w) - x, min(ry + rh, y + h) - y
        if left < right and top < bottom:
            visible[top:bottom, left:right] = 0
    raster = cv2.resize(frame[y:y+h, x:x+w], shape, interpolation=cv2.INTER_AREA)
    mask = cv2.resize(visible, shape, interpolation=cv2.INTER_NEAREST).astype(bool)
    return raster.astype(np.float32) / 255, mask


def read_pages(path, shape, crop):
    height, width = shape
    pages = []
    visible = np.ones(shape, bool)
    with pymupdf.open(path) as document:
        if document.needs_pass or not len(document):
            raise ValueError("The slide PDF must be unlocked and contain at least one page.")
        for page in document:
            region = page.rect
            if crop:
                x, y, w, h = crop
                region = pymupdf.Rect(x, y, x + w, y + h)
                if region.is_empty or not page.rect.contains(region):
                    raise ValueError(f"PDF crop is outside slide {page.number + 1}.")
            scale = min(width / region.width, height / region.height)
            pixmap = page.get_pixmap(matrix=pymupdf.Matrix(4 * scale, 4 * scale), colorspace=pymupdf.csGRAY,
                                     clip=region)
            image = np.frombuffer(pixmap.samples, np.uint8).reshape(pixmap.height, pixmap.width)
            target = (max(1, round(region.width * scale)), max(1, round(region.height * scale)))
            image = cv2.resize(image, target, interpolation=cv2.INTER_AREA)
            h, w = image.shape
            y, x = (height - h) // 2, (width - w) // 2
            raster = np.ones(shape, np.float32)
            raster[y:y+h, x:x+w] = image / 255
            pages.append(raster)
            bounds = np.zeros(shape, bool)
            bounds[y:y+h, x:x+w] = True
            visible &= bounds
    return pages, visible


def video_frames(container, stream, start, end, spacing):
    origin = float(stream.start_time * stream.time_base) if stream.start_time is not None else None
    sample_index = 0
    next_sample = start
    for frame in container.decode(stream):
        if frame.time is None:
            raise ValueError("The video contains frames without usable timestamps.")
        if origin is None:
            origin = frame.time
        seconds = frame.time - origin
        if seconds >= end:
            break
        if seconds >= next_sample:
            yield seconds, frame.to_ndarray(format="gray")
            sample_index = max(sample_index + 1, int((seconds - start) / spacing) + 1)
            next_sample = start + sample_index * spacing
