"""4x4 ArUco detection on light backgrounds and dark conveyor belts."""
from itertools import combinations
import math

import cv2
import numpy as np
from side_trial import group_faces

DICTIONARY = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
SQUARE = np.float32([[0, 0], [95, 0], [95, 95], [0, 95]])


def white_groups(image):
    """Group nearby light cells, keeping large background surfaces out of the fit."""
    # Reject brightly coloured box faces even if they are as bright as the print.
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    binary = cv2.inRange(hsv, (0, 0, 75), (179, 95, 255))
    limit = min(binary.shape) * .42
    mask = np.zeros_like(binary)
    pieces = []
    for c in cv2.findContours(binary, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)[0]:
        x, y, w, h = cv2.boundingRect(c)
        if min(w, h) >= 4 and max(w, h) <= limit and cv2.contourArea(c) >= 20:
            pieces.append(c)
            cv2.drawContours(mask, [c], 0, 255, -1)
    if not pieces:
        return
    # A single diagonal contact or a gap of one cell can separate components.
    seen = set()
    for radius in (6, 13):
        grown = cv2.dilate(mask, np.ones((2*radius+1,)*2, np.uint8))
        _, labels = cv2.connectedComponents(grown)
        clusters = {}
        for c in pieces:
            x, y = c[0, 0]
            clusters.setdefault(labels[y, x], []).append(c)
        for cluster in clusters.values():
            key = tuple(id(c) for c in cluster)
            if key in seen:
                continue
            seen.add(key)
            x, y, w, h = cv2.boundingRect(np.vstack(cluster))
            if min(w,h) >= 16 and max(w,h) <= limit:
                yield cluster


def candidates(cluster):
    """Fit the two dominant projected grid directions, without assuming a right angle."""
    points = np.vstack(cluster).reshape(-1, 2).astype(np.float32)
    vectors = []
    for c in cluster:
        poly = cv2.approxPolyDP(c, 1.6, True).reshape(-1, 2)
        vectors.extend(np.roll(poly, -1, axis=0)-poly)
    lines = np.float32(vectors)
    length = np.linalg.norm(lines, axis=1)
    lines = lines[length >= 5]
    if not len(lines):
        return
    # Doubled angles combine parallel sides with opposite contour directions.
    angles = np.arctan2(lines[:,1], lines[:,0])
    weights = np.linalg.norm(lines, axis=1)
    directions = []
    for i in np.argsort(-weights):
        if any(abs(math.sin(angles[i]-a)) < .28 for a in directions):
            continue
        nearby = np.abs(np.sin(angles-angles[i])) < .21
        directions.append(np.angle((weights[nearby]*np.exp(2j*angles[nearby])).sum())/2)
        if len(directions) == 4:
            break
    for a,b in combinations(sorted(directions), 2):
        if math.sin(b-a) < .52:
            continue
        basis = np.float32([[math.cos(a),math.sin(a)],[math.cos(b),math.sin(b)]])
        uv = points @ np.linalg.inv(basis)
        low,high = uv.min(0),uv.max(0)
        side = high-low+1
        if side.min() < 14 or side.max() > 2.6*side.min():
            continue
        # A fully black outer data row or column leaves just three visible cells.
        for cols, rows in ((4,4), (3,4), (4,3)):
            pitch = side / np.float32([cols, rows])
            for left in range(5-cols):
                for top in range(5-rows):
                    start = low - pitch * np.float32([1+left, 1+top])
                    yield (start + SQUARE/95 * pitch*6) @ basis


def recover(gray, quad, detector):
    if (quad < 0).any() or (quad >= (gray.shape[1],gray.shape[0])).any():
        return None
    tile = cv2.warpPerspective(gray, cv2.getPerspectiveTransform(quad, SQUARE), (96,96))
    cells = tile.reshape(6,16,6,16)[:,4:12,:,4:12].mean(axis=(1,3))
    threshold, _ = cv2.threshold(tile, 0, 255, cv2.THRESH_OTSU)
    if cells.max()-cells.min() < 50:
        return None
    bits = (cells > threshold).astype(np.uint8)
    if bits[[0,5]].any() or bits[:,[0,5]].any():
        return None
    # Add only the exterior white margin. All marker pixels come from the camera.
    padded = cv2.copyMakeBorder(tile,16,16,16,16,cv2.BORDER_CONSTANT,value=255)
    _, ids, _ = detector.detectMarkers(padded)
    if ids is not None and len(ids) == 1:
        marker = int(ids.flat[0])
        if DICTIONARY.getDistanceToId(bits[1:5,1:5].copy(), marker) == 0:
            return marker
    return None


def detect(image):
    # The contour tolerances were tuned on 640x480 frames. Keep the overlay
    # in the source coordinates even when the Pi sends a smaller JPEG.
    height, width = image.shape[:2]
    if 400 <= width < 640 and width*3 == height*4:
        normalized = cv2.resize(image,(640,480),interpolation=cv2.INTER_LINEAR)
        hits = detect_grid(normalized)
        if hits:
            return [(i,q*(width/640),method) for i,q,method in hits]
    return detect_grid(image)


def detect_grid(image):
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    detector = cv2.aruco.ArucoDetector(DICTIONARY)
    boxes, ids, _ = detector.detectMarkers(gray)
    hits = [] if ids is None else [(int(i),q.reshape(4,2),"raw") for i,q in zip(ids.flatten(),boxes)]
    for group in white_groups(image):
        for quad in candidates(group):
            center = tuple(map(float,quad.mean(0)))
            if any(cv2.pointPolygonTest(q, center, False) >= 0 for _,q,_ in hits):
                continue
            marker = recover(gray, quad, detector)
            if marker is not None:
                hits.append((marker, quad, "margin"))
                break
    return hits


def read_box_markers(image,hits,box_centers):
    height,width=image.shape[:2]
    detector_params=cv2.aruco.DetectorParameters()
    detector_params.errorCorrectionRate=0.
    detector=cv2.aruco.ArucoDetector(DICTIONARY,detector_params)
    gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY)
    for x,y in box_centers:
        if any(abs(q.mean(0)[0]/width-x)<.09 and abs(q.mean(0)[1]/height-y)<.15 for _,q,_ in hits):
            continue
        left,right=max(0,round((x-.09)*width)),min(width,round((x+.09)*width))
        top,bottom=max(0,round((y-.07)*height)),min(height,round((y+.15)*height))
        crop=gray[top:bottom,left:right]
        for sample in (crop,cv2.resize(crop,None,fx=.5,fy=.5,interpolation=cv2.INTER_AREA)):
            corners,ids,_=detector.detectMarkers(sample)
            if ids is None:
                continue
            scale=np.float32([crop.shape[1]/sample.shape[1],crop.shape[0]/sample.shape[0]])
            hits.extend((int(marker),quad.reshape(4,2)*scale+np.float32([left,top]),"crop")
                        for marker,quad in zip(ids.flat,corners))
            break


def observe(image,*,blue_centers=(),box_centers=()):
    hits = detect(image)
    height,width = image.shape[:2]
    if not hits and blue_centers and width>=640:
        for reduced_width in (352,320):
            size=(reduced_width,round(height*reduced_width/width))
            reduced=cv2.resize(image,size,interpolation=cv2.INTER_AREA)
            if reduced_width==320:
                blurred=cv2.GaussianBlur(reduced,(0,0),1.2)
                reduced=cv2.addWeighted(reduced,1.7,blurred,-.7,0)
            scale=np.float32([width/size[0],height/size[1]])
            for marker,quad,method in detect_grid(reduced):
                x,y=quad.mean(0)/np.float32(size)
                if any(abs(x-bx)<.10 and abs(y-by)<.17 for bx,by in blue_centers):
                    hits.append((marker,quad*scale,method))
            if hits:
                break
    if box_centers:
        read_box_markers(image,hits,box_centers)
    ids = group_faces(hits)
    return hits, dict(ids=ids, faces=[i for i,_,_ in hits], merged=len(ids)<len(hits),
                      margin=any(m=="margin" for _,_,m in hits))


def draw(image, hits, ids, stable):
    result = image.copy()
    color = (107,235,67) if stable else (38,195,255)
    for _, quad, _ in hits:
        points = np.rint(quad).astype(np.int32)
        cv2.polylines(result,[points],True,color,2,cv2.LINE_AA)
    labels = [(marker,q) for marker,q,_ in hits]
    if len(ids) < len(hits):
        labels = [(ids[0], np.vstack([q for _,q,_ in hits]))]
    for marker, quad in labels:
        x,y = np.rint(quad).astype(np.int32).min(axis=0)
        x,y = min(x, image.shape[1]-86), max(y, 30)
        cv2.rectangle(result, (x,y-29), (x+82,y-4), color, -1)
        cv2.putText(result,f"ID {marker}",(x+6,y-10),cv2.FONT_HERSHEY_SIMPLEX,.6,(10,30,30),2,cv2.LINE_AA)
    return result


def verdict(summaries, expected):
    votes = [summary["ids"] for summary in summaries]
    seen = [i for ids in votes for i in ids]
    detected = None
    if any(len(ids)>1 for ids in votes) or len(set(seen))>1:
        status = "AMBIGUOUS"
    elif len(seen)<2:
        status = "UNSTABLE" if seen else "NO MARKER"
    else:
        detected = seen[0]
        status = "MATCH" if detected == expected else "MISMATCH"
    return dict(expected=expected, detected=detected, status=status, frames=votes,
                merged_frames=sum(info["merged"] for info in summaries))


def inspect(frames, expected):
    observations = [observe(frame) for frame in frames]
    result = verdict([info for _,info in observations],expected)
    votes = result["frames"]
    best = max(range(len(votes)), key=lambda i: (len(votes[i]), len(observations[i][0])))
    image = draw(frames[best], observations[best][0], votes[best], result["status"]=="MATCH")
    return result, image
