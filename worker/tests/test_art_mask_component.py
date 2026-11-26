from PIL import Image, ImageDraw

from worker.art_derivatives import _apply_mask


def test_body_component_preserves_pixels_and_removes_detached_sheet_heading():
    image=Image.new('RGBA',(60,70),(255,247,222,255))
    draw=ImageDraw.Draw(image)
    draw.rectangle((2,0,55,4),fill=(20,30,40,255))
    draw.rectangle((12,14,48,62),fill=(145,60,190,255))
    expected=image.copy()
    masked=_apply_mask(image,{'mode':'edge_connected','color':[255,247,222],'tolerance':20,'keep_largest_component':True})
    assert masked.getchannel('A').getbbox()==(12,14,49,63)
    for y in range(14,63):
        for x in range(12,49):assert masked.getpixel((x,y))==expected.getpixel((x,y))
