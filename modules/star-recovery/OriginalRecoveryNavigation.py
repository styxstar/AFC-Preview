from __future__ import annotations
import math,time,random,cv2
from math import degrees,atan
from time import sleep,monotonic
from copy import copy
from EDlogger import logger
from Screen_Regions import Quad
from MachineLearning import ModelType
from EDAPEarlyFSD import compass_point_geometry

class _Original:
    def get_nav_offset(self, scr_reg) -> CompassOffset | None:
        """ Determine the x,y offset from center of the compass of the nav point.
        @return: Returns the x,y,z value as x,y in degrees (-90 to 90) and z as 1 or -1.
        {'x': x.xx, 'y': y.yy, 'z': -1.0|0.0|+1.0,'roll': r.rr, 'pit': p.pp, 'yaw': y.yy} | None
        Where 'roll' is:
           -180deg (6 o'clock anticlockwise) to
            0deg (12 o'clock) to
            180deg (6 o'clock clockwise)
        """
        full_compass_image = None
        # full_compass_image = scr_reg.capture_region(self.scr, 'compass', inv_col=False)
        full_compass_image = scr_reg.capture_region_percent(self.scr, 'compass')
        if full_compass_image is None:
            self.afc.heat_crop = None
            return None

        # ML test
        max_val = 0.0
        compass_quad = Quad()
        # pt = [0.0, 0.0]
        n_max_val = 0.0
        n_compass_quad = Quad()
        # n_pt = [0.0, 0.0]
        b_max_val = 0.0
        b_compass_quad = Quad()
        # b_pt = [0.0, 0.0]
        full_compass_image2 = cv2.cvtColor(full_compass_image, cv2.COLOR_BGRA2BGR)
        ml_res = self.mach_learn.model_predict(ModelType.Compass, full_compass_image2, '')
        if self.live_vision is not None:
            self.live_vision.publish('compass', full_compass_image2, ml_res)
        if ml_res and len(ml_res) > 0:
            for ml in ml_res:
                if ml.class_name == 'compass':
                    max_val = ml.match_pct
                    compass_quad = ml.bounding_quad
                    # pt = [compass_quad.left, compass_quad.top]
                if ml.class_name == 'navpoint':
                    n_max_val = ml.match_pct
                    n_compass_quad = ml.bounding_quad
                    # n_pt = [n_compass_quad.left, n_compass_quad.top]
                if ml.class_name == 'navpoint-behind':
                    b_max_val = ml.match_pct
                    b_compass_quad = ml.bounding_quad
                    # b_pt = [b_compass_quad.left, b_compass_quad.top]

        # Re-evaluate the highest-confidence geometrically valid candidates in AFC.
        # The previous last-match selection could choose a background star, then
        # clamp its position into an apparently valid direction.
        if (self.afc.active or self.afc.early.owned) and ml_res:
            compasses=[m for m in ml_res if m.class_name=='compass']
            if compasses:
                best=max(compasses,key=lambda m:m.match_pct)
                max_val,compass_quad=best.match_pct,best.bounding_quad
                points={'navpoint':[],'navpoint-behind':[]}
                for m in ml_res:
                    if m.class_name not in points:continue
                    if compass_point_geometry(compass_quad,m.bounding_quad,self._nav_cor_x,self._nav_cor_y) is not None:
                        points[m.class_name].append(m)
                    else:
                        logger.debug('AFC: rejected off-sphere %s confidence=%.3f',m.class_name,m.match_pct)
                front=max(points['navpoint'],key=lambda m:m.match_pct,default=None)
                behind=max(points['navpoint-behind'],key=lambda m:m.match_pct,default=None)
                n_max_val,n_compass_quad=(front.match_pct,front.bounding_quad) if front else (0.,Quad())
                b_max_val,b_compass_quad=(behind.match_pct,behind.bounding_quad) if behind else (0.,Quad())
                if min(n_max_val,b_max_val)>=.70 and abs(n_max_val-b_max_val)<.05:
                    logger.debug('AFC: rejected ambiguous front/behind compass %.3f/%.3f',n_max_val,b_max_val)
                    n_max_val=b_max_val=0.

        # Check compass
        if self.afc.active or self.afc.early.owned:
            self.afc.heat_crop = None
        if max_val == 0.0:
            # Log screenshot for diagnostics/training
            if self.debug_images:
                f = get_timestamped_filename('[get_nav_offset] no_compass_match', '', 'png')
                cv2.imwrite(f'{self.debug_image_folder}/{f}', full_compass_image2)
            return None
        if self.afc.active or self.afc.early.owned:
            self.afc.heat_crop = None
            if max_val >= .8:
                w,h = compass_quad.width, compass_quad.height
                l = max(0, int(compass_quad.right + .10*w))
                r = min(full_compass_image.shape[1], int(compass_quad.right + 1.40*w))
                t = max(0, int(compass_quad.top - .12*h))
                b = min(full_compass_image.shape[0], int(compass_quad.top + .72*h))
                if r-l >= 15 and b-t >= 10:
                    self.afc.heat_crop = (monotonic(), full_compass_image[t:b,l:r].copy())

        # Remember actual model-localized compass geometry even when the point is missing.
        if self.afc.active or self.afc.early.owned:
            self.afc.early.remember_compass(scr_reg.reg_pct['compass']['rect'],compass_quad,full_compass_image.shape,max_val)

        # Check navpoint
        if n_max_val == 0.0 and b_max_val == 0.0:
            # Log screenshot for diagnostics/training
            if self.debug_images:
                f = get_timestamped_filename('[get_nav_offset] no_navpoint_match', '', 'png')
                cv2.imwrite(f'{self.debug_image_folder}/{f}', full_compass_image2)
            return None

        # Check if the Nav Point is visible. If not, the Nav Point Behind may be visible
        if n_max_val > b_max_val:
            final_z_pct = 1.0  # Ahead
            n_compass_quad = n_compass_quad
        else:
            final_z_pct = -1.0  # Behind
            n_compass_quad = b_compass_quad

        # get wid/hgt of templates
        # c_left = scr_reg.reg['compass']['rect'][0]
        # c_top = scr_reg.reg['compass']['rect'][1]
        compass_region = Quad.from_rect(scr_reg.reg['compass']['rect'])
        # wid = scr_reg.templates.template['navpoint']['width']
        # hgt = scr_reg.templates.template['navpoint']['height']

        # cut out the compass from the region
        # pad = 5
        # compass_image = Screen.crop_image_pix(full_compass_image, compass_quad)

        # find the nav point within the compass box
        # navpt_image, (n_minVal, n_maxVal, n_minLoc, n_maxLoc), match = scr_reg.match_template_in_image_x3(compass_image, 'navpoint')
        # navpt_image_beh, (n_minVal, n_maxVal_beh, n_minLoc, n_maxLoc_beh), match_beh = scr_reg.match_template_in_image_x3(compass_image, 'navpoint-behind')

        # n_pt = n_maxLoc
        # n_pt_beh = n_maxLoc_beh

        # compass_x_min = 0
        # compass_x_max = compass_quad.get_width() - n_compass_quad.get_width()
        # compass_y_min = 0
        # compass_y_max = compass_quad.get_height() - n_compass_quad.get_height()

        # Check if the Nav Point is visible. If not, the Nav Point Behind may be visible
        # if n_maxVal > scr_reg.navpoint_match_thresh:
        #     final_z_pct = 1.0  # Ahead
        #     n_pt = n_maxLoc
        # else:
        #     final_z_pct = -1.0  # Behind
        #     n_pt = n_maxLoc_beh

        # Continue calc
        if compass_quad.width-n_compass_quad.width<4 or compass_quad.height-n_compass_quad.height<4: return None
        final_x_pct = 2*(((n_compass_quad.left-compass_quad.left) / (compass_quad.width - n_compass_quad.width)) - 0.5)  # X as percent (-1.0 to 1.0, 0.0 in the center)
        final_x_pct = final_x_pct - self._nav_cor_x
        final_x_pct = max(min(final_x_pct, 1.0), -1.0)

        final_y_pct = -2*(((n_compass_quad.top-compass_quad.top) / (compass_quad.height - n_compass_quad.height)) - 0.5)  # Y as percent (-1.0 to 1.0, 0.0 in the center)
        final_y_pct = final_y_pct - self._nav_cor_y
        final_y_pct = max(min(final_y_pct, 1.0), -1.0)
        if self.afc.active or self.afc.early.owned:
            # A point outside the compass sphere creates saturated +/-90 artifacts.
            if math.hypot(final_x_pct,final_y_pct)>1.08:
                logger.debug('AFC: rejected impossible compass geometry x=%.3f y=%.3f',final_x_pct,final_y_pct)
                return None

        # Calc angle in degrees starting at 0 deg at 12 o'clock and increasing clockwise
        # so 3 o'clock is +90° and 9 o'clock is -90°.
        final_roll_deg = 0.0
        if final_x_pct > 0.0:
            final_roll_deg = 90 - degrees(atan(final_y_pct/final_x_pct))
        elif final_x_pct < 0.0:
            final_roll_deg = -90 - degrees(atan(final_y_pct/final_x_pct))
        elif final_y_pct < 0.0:
            final_roll_deg = 180.0

        # 'longitudinal' radius of compass at given 'latitude'
        lng_rad_at_lat = math.cos(math.asin(final_y_pct))
        lng_rad_at_lat = max(lng_rad_at_lat, 0.001)  # Prevent div by zero

        # 'Latitudinal' radius of compass at given 'longitude'
        lat_rad_at_lng = math.sin(math.acos(final_x_pct))
        lat_rad_at_lng = max(lat_rad_at_lng, 0.001)  # Prevent div by zero

        # Pitch and yaw as a % of the max as defined by the compass circle
        pit_pct = max(min(final_y_pct/lat_rad_at_lng, 1.0), -1.0)
        yaw_pct = max(min(final_x_pct/lng_rad_at_lat, 1.0), -1.0)

        if final_z_pct > 0:
            final_pit_deg = (-1 * degrees(math.acos(pit_pct))) + 90  # Y in deg (-90.0 to 90.0, 0.0 in the center)
            final_yaw_deg = (-1 * degrees(math.acos(yaw_pct))) + 90  # X in deg (-90.0 to 90.0, 0.0 in the center)
        else:
            if final_y_pct > 0:
                final_pit_deg = degrees(math.acos(pit_pct)) + 90  # Y in deg (-90.0 to 90.0, 0.0 in the center)
            else:
                final_pit_deg = degrees(math.acos(pit_pct)) - 270  # Y in deg (-90.0 to 90.0, 0.0 in the center)

            if final_x_pct > 0:
                final_yaw_deg = degrees(math.acos(yaw_pct)) + 90  # X in deg (-90.0 to 90.0, 0.0 in the center)
            else:
                final_yaw_deg = degrees(math.acos(yaw_pct)) - 270  # X in deg (-90.0 to 90.0, 0.0 in the center)

        result = {'x': round(final_x_pct, 4), 'y': round(final_y_pct, 4), 'z': round(final_z_pct, 2),
                  'roll': round(final_roll_deg, 2), 'pit': round(final_pit_deg, 2), 'yaw': round(final_yaw_deg, 2),
                  'afc_conf': min(max_val, n_max_val if final_z_pct > 0 else b_max_val)}

        # Draw box around region
        if self.debug_overlay:
            border = 10  # border to prevent the box from interfering with future matches
            # left = c_left + compass_quad.left
            # top = c_top + compass_quad.top
            # Copy compass quad and offset to screen co-ords
            compass_to_screen = copy(compass_quad)
            compass_to_screen.offset(compass_region.left, compass_region.top)
            compass_with_border = copy(compass_to_screen)
            compass_with_border.inflate(border, border)
            nav_to_screen = copy(n_compass_quad)
            nav_to_screen.offset(compass_region.left, compass_region.top)

            self.overlay.overlay_rect('compass', (compass_with_border.left, compass_with_border.top), (compass_with_border.right, compass_with_border.bottom), (0, 255, 0), 2)
            self.overlay.overlay_rect('nav', (nav_to_screen.left, nav_to_screen.top), (nav_to_screen.right, nav_to_screen.bottom), (0, 255, 0), 2)
            self.overlay.overlay_floating_text('compass', f'Com: {max_val:5.2f} > {scr_reg.compass_match_thresh}', compass_with_border.left, compass_with_border.top - 65, (0, 255, 0))
            self.overlay.overlay_floating_text('nav', f'Nav: {n_max_val:5.2f} > {scr_reg.navpoint_match_thresh}', compass_with_border.left, compass_with_border.top - 45, (0, 255, 0))
            self.overlay.overlay_floating_text('nav_beh', f'NavB: {b_max_val:5.2f}', compass_with_border.left, compass_with_border.top - 25, (0, 255, 0))
            self.overlay.overlay_floating_text('compass_rpy', f'r: {round(final_roll_deg, 2)} p: {round(final_pit_deg, 2)} y: {round(final_yaw_deg, 2)}', compass_with_border.left, compass_with_border.bottom, (0, 255, 0))
            self.overlay.overlay_paint()

        if self.cv_view:
            # icompass_image_d = cv2.cvtColor(compass_image_gray, cv2.COLOR_GRAY2RGB)
            icompass_image_d = full_compass_image
            self.draw_match_rect(icompass_image_d, (compass_quad.left, compass_quad.top), (compass_quad.right, compass_quad.bottom), (0, 0, 255), 2)
            # cv2.rectangle(icompass_image_display, pt, (pt[0]+c_wid, pt[1]+c_hgt), (0, 0, 255), 2)
            # self.draw_match_rect(compass_image, n_pt, (n_pt[0] + wid, n_pt[1] + hgt), (255,255,255), 2)
            self.draw_match_rect(icompass_image_d, (n_compass_quad.left, n_compass_quad.top), (n_compass_quad.right, n_compass_quad.bottom), (0, 255, 0), 1)
            # cv2.rectangle(icompass_image_display, (pt[0]+n_pt[0]-pad, pt[1]+n_pt[1]-pad), (pt[0]+n_pt[0] + wid-pad, pt[1]+n_pt[1] + hgt-pad), (0, 0, 255), 2)

            #   dim = (int(destination_width/3), int(destination_height/3))

            #   img = cv2.resize(dst_image, dim, interpolation =cv2.INTER_AREA)
            icompass_image_d = cv2.rectangle(icompass_image_d, (0, 0), (1000, 60), (0, 0, 0), -1)
            cv2.putText(icompass_image_d, f'Compass: {max_val:5.4f} > {scr_reg.compass_match_thresh:5.2f}', (1, 10), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 255), 1, cv2.LINE_AA)
            cv2.putText(icompass_image_d, f'Nav Point: {n_max_val:5.4f} > {scr_reg.navpoint_match_thresh:5.2f}', (1, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 255), 1, cv2.LINE_AA)
            # cv2.putText(icompass_image_d, f'Result: {result}', (1, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 255), 1, cv2.LINE_AA)
            cv2.putText(icompass_image_d, f'x: {final_x_pct:5.2f} y: {final_y_pct:5.2f} z: {final_z_pct:5.2f}', (1, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 255), 1, cv2.LINE_AA)
            cv2.putText(icompass_image_d, f'r: {final_roll_deg:5.2f}deg p: {final_pit_deg:5.2f}deg y: {final_yaw_deg:5.2f}deg', (1, 55), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 255), 1, cv2.LINE_AA)
            self._cv_preview('compass', icompass_image_d)


        return result

    def sun_avoid(self, scr_reg, scooping: bool):
        """ Use to orient the ship to not be pointing right at the Sun
        Checks brightness in the region in front of us, if brightness exceeds a threshold
        then will pitch up until below threshold.
        @param scooping: Are we scooping this star?
        @param scr_reg:
        @return:
        """
        logger.debug('align= avoid sun')

        sleep(0.5)

        # close to core the 'sky' is very bright with close stars, if we are pitch due to a non-scoopable star
        #  which is dull red, the star field is 'brighter' than the sun, so our sun avoidance could pitch up
        #  endlessly. So we will have a fail_safe_timeout to kick us out of pitch up if we've pitch past 110 degrees,
        #  but we'll add 3 more second for pad in case the user has a higher pitch rate than the vehicle can do
        fail_safe_timeout = (120/self.pitchrate)+3
        starttime = time.time()

        # if sun in front of us, then keep pitching up until it is below us
        while self.is_sun_dead_ahead(scr_reg):
            self.afc.star_recovery.check()
            self.keys.send('PitchUpButton', state=1)

            # check if we are being interdicted
            interdicted = self.interdiction_check()
            if interdicted:
                # Continue journey after interdiction
                self.set_throttle_0()

            # if we are pitching more than N seconds break, may be in high density area star area (close to core)
            if (time.time()-starttime) > fail_safe_timeout:
                logger.debug('sun avoid failsafe timeout')
                print("sun avoid failsafe timeout")
                break

        sleep(0.35)                 # up slightly so not to overheat when scooping
        # Some ships heat up too much and need pitch up a little further
        if self.sunpitchuptime > 0.0:
            sleep(self.sunpitchuptime)
        self.keys.send('PitchUpButton', state=0)

        # Some ships run cool so need to pitch down a little if we are scooping
        if scooping and self.sunpitchuptime < 0.0:
            self.keys.send('PitchDownButton', state=1)
            sleep(-1.0 * self.sunpitchuptime)
            self.keys.send('PitchDownButton', state=0)

    def position(self, scr_reg, did_refuel=True):
        """ Position() happens after a refuel and performs
            - accelerate past sun
            - perform Discovery scan
            - perform fss (if enabled)
        @param scr_reg:
        @param did_refuel:
        @return:
        """
        logger.debug('position')
        add_time = 12

        self.set_throttle_100()

        self.vce.say("Passing star")

        # Need time to move past Sun, account for slowed ship if refueled
        pause_time = add_time
        if self.config["EnableRandomness"]:
            pause_time = pause_time+random.randint(0, 3)
        # need time to get away from the Sun so heat will dissipate before we use FSD
        self.afc.early.position_wait(pause_time)

        if self.config["ElwScannerEnable"]:
            self.fss_detect_elw(scr_reg)
            if self.config["EnableRandomness"]:
                sleep(random.randint(0, 3))
            sleep(3)
        else:
            self.afc.early.position_wait(5)  # since not doing FSS, need to give a little more time to get away from Sun, for heat

        self.vce.say("Maneuvering")

        logger.debug('position=complete')
        self.afc.early.positioned = True
        self.afc.early.startup_positioned=False;self.afc.early.startup_pending=False
        return True

get_nav_offset = _Original.get_nav_offset
sun_avoid = _Original.sun_avoid
position = _Original.position
