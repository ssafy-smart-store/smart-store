"""Offline left-exit observation for a fixed camera. No actuator interface."""
import cv2
import numpy as np


def box_positions(frame,marker):
    if marker not in (0,2,3):
        raise ValueError("왼쪽 시험 상품 ID 0, 2, 3만 지원")
    height,width=frame.shape[:2]
    hsv=cv2.cvtColor(frame,cv2.COLOR_BGR2HSV)
    if marker==0:
        mask=cv2.inRange(hsv,(0,95,90),(9,255,255)) | cv2.inRange(hsv,(170,95,90),(179,255,255))
    elif marker==2:
        mask=cv2.inRange(hsv,(13,95,100),(36,255,255))
    else:
        mask=cv2.inRange(hsv,(95,85,60),(135,255,255))
    mask[:int(.54*height)]=0
    mask=cv2.morphologyEx(mask,cv2.MORPH_OPEN,np.ones((3,3),np.uint8))
    positions=[]
    for contour in cv2.findContours(mask,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)[0]:
        if cv2.contourArea(contour)<.0008*width*height:
            continue
        x,y,w,h=cv2.boundingRect(contour)
        positions.append(((x+w/2)/width,(y+h/2)/height))
    return positions


class LeftExitWatch:
    """Report visual evidence only. The chute and actual delivery remain unverified."""
    def __init__(self,marker,*,start_x=.55,exit_min_y=.68):
        if marker not in (0,2,3):
            raise ValueError("왼쪽 출구만 지원")
        self.marker=marker
        self.start_x=start_x
        self.exit_min_y=exit_min_y
        self.state="waiting"
        self.last_stamp=None
        self.last_x=None
        self.ready=self.near=self.empty=0

    def update(self,stamp,ids,positions):
        if self.state in ("review","exit_candidate"):
            return self.state
        if (self.last_stamp is not None and not 0<stamp-self.last_stamp<=.45
                or ids not in ([],[self.marker]) or len(positions)>1):
            self.state="review"
        elif self.state=="waiting":
            visible=positions and positions[0][0]>self.start_x and ids==[self.marker]
            self.ready=self.ready+1 if visible else 0
            if self.ready>=3:
                self.state="tracking"
                self.last_x=positions[0][0]
        elif positions:
            x,y=positions[0]
            if self.empty or not -.15<=x-self.last_x<=.05:
                self.state="review"
            self.last_x=x
            self.near=self.near+1 if x<.23 and y>self.exit_min_y else 0
        elif self.near<3 or ids:
            self.state="review"
        else:
            self.empty+=1
            if self.empty>=3:
                self.state="exit_candidate"
        self.last_stamp=stamp
        return self.state
