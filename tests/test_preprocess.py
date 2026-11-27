import cv2
import numpy as np
import pytest

from letter_explainer import preprocess, synthetic


def gray(image):
    return cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)


def test_estimate_skew_finds_the_tilt(page):
    tilted = preprocess.rotate_by(page, 3.0)  # 3 degrees counter-clockwise
    assert preprocess.estimate_skew(gray(tilted)) == pytest.approx(-3.0, abs=0.3)


def test_estimate_skew_of_a_straight_page_is_zero(page):
    assert abs(preprocess.estimate_skew(gray(page))) <= 0.2


def test_find_page_corners_in_a_photo(page):
    photo, true_corners = synthetic.photograph(page, seed=1)
    found = preprocess.find_page_corners(photo)
    assert found is not None
    assert np.abs(found - true_corners).max() < 0.02 * max(photo.shape[:2])


def test_find_page_corners_in_a_photo_with_a_shadow(page):
    photo, true_corners = synthetic.photograph(synthetic.add_shadow(page), seed=3)
    found = preprocess.find_page_corners(photo)
    assert found is not None
    assert np.abs(found - true_corners).max() < 0.02 * max(photo.shape[:2])


def test_find_page_corners_of_an_already_cropped_page_is_none(page):
    assert preprocess.find_page_corners(page) is None


def test_flatten_page_gives_a_page_shaped_image(page):
    photo, corners = synthetic.photograph(page, seed=2)
    flat = preprocess.flatten_page(photo, preprocess.find_page_corners(photo))
    height, width = flat.shape[:2]
    assert width / height == pytest.approx(210 / 297, abs=0.005)  # exact A4 proportions


def _paper_spread(image) -> float:
    """Brightness difference between blank-paper patches in the four page corners."""
    h, w = image.shape
    patches = [image[y : y + 50, x : x + 50] for y in (60, h - 110) for x in (60, w - 110)]
    values = [float(np.median(p)) for p in patches]
    return max(values) - min(values)


def test_remove_shadows_makes_the_paper_evenly_white(page):
    shadowed = gray(synthetic.add_shadow(page))
    assert _paper_spread(shadowed) > 40
    assert _paper_spread(preprocess.remove_shadows(shadowed)) < 15


def test_ensure_resolution_enlarges_small_pages_only(page):
    small = cv2.resize(page, None, fx=0.5, fy=0.5)
    enlarged, factor = preprocess.ensure_resolution(small)
    assert enlarged.shape[1] == preprocess.TARGET_WIDTH and factor == pytest.approx(2.0, abs=0.01)
    unchanged, factor = preprocess.ensure_resolution(page)
    assert unchanged is page and factor == 1.0


def test_rotate_quarter_undoes_a_sideways_page(page):
    sideways = cv2.rotate(page, cv2.ROTATE_90_COUNTERCLOCKWISE)
    assert np.array_equal(preprocess.rotate_quarter(sideways, 90), page)
