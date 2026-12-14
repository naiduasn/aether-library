// Opt-in revised lake shade. lake.surface keeps its waves, controls and lake_shade; a scene that attaches
// skyfill calls skyfill_lake in their place. Reuses lake_height and lake_detail from lake.surface.
// Units are metres, seconds and radians, linear radiance, +y up.

// Callbacks the composed scene defines.
bool skyfill_blocked(float3 o, float3 d, float t, thread const Pose* poses, float depth);  // a subject within depth along d
// Nearest subject along d shaded, or col on a miss; depth is the limit in and the hit distance out.
float3 skyfill_subjects(float3 o, float3 d, float t, SceneLight L, thread const Pose* poses, thread float& depth, float3 col);
float3 skyfill_local(float3 p, float3 n, float t, thread const Pose* poses);  // firefly irradiance, local_gain and limit applied
// Visible emitters along a ray from o; depth is the nearest hit from o. eye_distance is the camera's
// distance to o, so a reflected fly's footprint follows the full camera->water->source path.
float3 skyfill_emitter_glow(float3 o, float3 d, float t, float pixel_rad, float depth, float eye_distance);

constant float SKYFILL_ETA = 1.333;  // water's refractive index
// Solid-angle integral of scene_sky's sun disc and aureole per unit sunColor * day: 2.5 pi / 900 + about .024.
// The reflected sky leaves the sun out, so the sun reaches the water once, through this glint.
constant float SKYFILL_SUN_E = .033;
constant float SKYFILL_FAR = 1.e5;

// Unpolarised Fresnel reflectance from air into water, at cosine ci from the facet normal.
float skyfill_fresnel(float ci) {
    ci = sat(ci);
    float ct = sqrt(1. - (1. - ci * ci) / sq(SKYFILL_ETA));
    float rs = (ci - SKYFILL_ETA * ct) / (ci + SKYFILL_ETA * ct);
    float rp = (SKYFILL_ETA * ci - ct) / (SKYFILL_ETA * ci + ct);
    return .5 * (rs * rs + rp * rp);
}
// Smith masking for Beckmann slopes of mean square m2, Walter et al.'s rational fit.
float skyfill_mask(float cv, float m2) {
    if (cv <= 0.)
        return 0.;
    cv = min(cv, 1.);
    float a = cv / sqrt(max(m2 * (1. - cv * cv), 1.e-12));
    return a < 1.6 ? (3.535 * a + 2.181 * a * a) / (1. + 2.276 * a + 2.577 * a * a) : 1.;
}
// Mean square slope of lake.surface's trace octaves (x), and of those finer than the normal filter e (y).
// A sine of amplitude a and wavenumber k with lake_wave's crest term has slope variance (a k)^2 (1 + crest^2) / 2.
float2 skyfill_slopes(constant LakeControls& c, float e) {
    float k = TAU / c.wavelength_m, a = c.wave_height_m;
    float2 v = float2(0., .004);  // fixed capillary floor; no wind drives the lake yet
    for (int i = 0; i < c.shade_octaves; i++) {
        float s = sq(a * k) * .5 * (1. + sq(c.crest));
        v.x += i < c.trace_octaves ? s : 0.;
        v.y += TAU / k < 4. * e ? s : 0.;
        a *= .51;
        k *= 1.86;
    }
    return v;
}
// Sphere occlusion of the hemisphere around n, exact for a sphere above the horizon (Quilez).
float skyfill_sphere_ao(float3 p, float3 n, float3 centre, float radius) {
    float3 di = centre - p;
    // Inside a contact proxy the centre can cross the receiver. Extend the
    // boundary response continuously instead of normalizing the zero vector.
    float l = max(length(di), radius);
    float nl = dot(n, di / l), h2 = sq(max(l / radius, 1.001)), k2 = 1. - h2 * nl * nl;
    float res = max(0., nl) / h2;
    if (k2 > .001) {
        res = nl * acos(clamp(-nl * sqrt((h2 - 1.) / (1. - nl * nl)), -1., 1.)) - sqrt(k2 * (h2 - 1.));
        res = (res / h2 + atan(sqrt(k2 / (h2 - 1.)))) / PI;
    }
    return sat(res);
}
// How much a caster sphere blocks the ray p + u w, u > 0. The edge softens with distance, so a
// shadow is sharp where a subject meets the water and widens away from it.
float skyfill_block(float3 p, float3 w, float3 centre, float radius) {
    float3 oc = centre - p;
    float b = dot(oc, w), off = length(oc - b * w), soft = .15 * radius + .02 * max(b, 0.);
    return (1. - ss(radius - soft, radius + soft, off)) * ss(-.5 * radius, .5 * radius, b);
}

// Quality 0 sends no secondary rays: caster shadows and occlusion come from the bounding spheres alone and the
// water hides low reflected rays statistically. Quality 1 traces the sun and the reflected ray.
float3 skyfill_lake(constant LakeControls& c, constant SkyfillControls& s, float3 o, float3 d, float t, SceneLight L,
                    thread const float4* casters, int count, thread const Pose* poses, float pixel_rad,
                    thread float& depth) {
    if (d.y > -.0001) {
        depth = SKYFILL_FAR;
        return scene_sky(L, d);
    }
    // Intersection: the water lies between level -+ A, so march that slab for the first crossing and refine it.
    float A = c.wave_height_m * (1. + c.crest) / .49 + .001;  // lake_wave's sum, a (1 + crest) per octave, ratio .51
    float u = 0.;
    if (o.y > lake_height(c, o.xz, t)) {
        float lo = max(0., (c.level_m + A - o.y) / d.y), hi = min((c.level_m - A - o.y) / d.y, SKYFILL_FAR);
        // A fixed iteration count skips entire crests at shallow angles. Budget
        // samples by distance through the slab, with a finite far-field cap.
        if (lo >= hi) {
            depth = SKYFILL_FAR;
            return scene_sky(L, d);
        }
        float start = lo, span = hi - lo;
        float flo = o.y + lo * d.y - lake_height(c, o.xz + lo * d.xz, t);
        int steps = int(clamp(1. + 64. * span / c.wavelength_m, 8., s.quality > 0 ? 512. : 24.));
        u = SKYFILL_FAR;
        for (int i = 1; i <= steps; i++) {
            float v = start + span * (float(i) / steps);
            float f = o.y + v * d.y - lake_height(c, o.xz + v * d.xz, t);
            if (f <= 0.) {
                hi = v;
                // Bisect before interpolating to avoid a secant stuck on a flat crest.
                for (int j = 0; j < 6; j++) {
                    float mid = .5 * (lo + hi);
                    float h = o.y + mid * d.y - lake_height(c, o.xz + mid * d.xz, t);
                    if (h > 0.) { lo = mid; flo = h; }
                    else { hi = mid; f = h; }
                }
                u = lo + (hi - lo) * flo / max(flo - f, 1.e-12);
                break;
            }
            lo = v;
            flo = f;
        }
        if (u >= SKYFILL_FAR) {
            depth = SKYFILL_FAR;
            return scene_sky(L, d);
        }
    }
    depth = u;
    float3 p = o + u * d;

    // The true heightfield normal over a filter that grows with the pixel footprint.
    float e = .008 + min(u * .6 * pixel_rad, .25);
    float y = lake_detail(c, p.xz, t);
    float3 n = normalize(float3(y - lake_detail(c, p.xz + float2(e, 0), t), e, y - lake_detail(c, p.xz + float2(0, e), t)));
    float dn = dot(n, d);
    if (dn >= 0.)  // a back-facing facet seen at grazing: tilt it just toward the eye
        n = normalize(n - d * (dn + .01));
    float2 m2 = skyfill_slopes(c, e);
    float3 v = -d, r = reflect(d, n);
    float F = skyfill_fresnel(dot(n, v)), l = L.day;

    // Caster shadow toward the sun, contact occlusion, and their strength.
    float3 deep = mix(c.deep_night, c.deep_day, l);
    float sunlit = 1., ao = 0., k = c.shadow * s.contact;
    for (int i = 0; i < count; i++) {
        float R = casters[i].w;
        if (R <= 0.)
            continue;
        // Casters are bounding spheres, shrunk to .6 for the preview; quality 1 traces the shape instead.
        if (s.quality == 0 && L.sun.y > 0.)
            sunlit = min(sunlit, 1. - skyfill_block(p, L.sun, casters[i].xyz, .6 * R));
        ao = max(ao, skyfill_sphere_ao(p, float3(0, 1, 0), casters[i].xyz, .6 * R));
    }
    if (s.quality > 0 && count > 0 && k > 0. && L.sun.y > 0.)
        sunlit = skyfill_blocked(p, L.sun, t, poses, SKYFILL_FAR) ? 0. : 1.;

    // Water body: authored upwelling colour; the sun's share of it, at most .6, falls in shadow.
    // Tilted facets can still face a setting sun. Fade both direct terms
    // through the last 1.15 degrees so the visibility cutoff is continuous.
    float sunVisibility = ss(0., .02, L.sun.y);
    float sunShare = .6 * ss(-.05, .25, L.sun.y) * sunVisibility;
    float3 body = deep * mix(1., (1. - sunShare * (1. - sunlit)) * (1. - ao), k);
    float3 alb = .05 * c.deep_day / max(max(c.deep_day.x, c.deep_day.y), max(c.deep_day.z, 1.e-4));  // ~5% diffuse
    body += alb * skyfill_local(p, n, t, poses) / PI;

    // Reflected environment: the authored tint, or the scene sky without its sun, above the horizon.
    float ry = max(r.y, 0.);
    float3 authored = mix(c.reflect_night, c.reflect_day, l);
    float3 env = mix(authored * (.2 + .8 * exp(-ry * 4.)), mix(L.horizon, L.zenith, sqrt(ry)), s.environment);
    // Water hides low reflected rays. They see more water, which at grazing is half horizon, half body.
    float3 water = .5 * (deep + mix(authored, L.horizon, s.environment));
    if (s.quality > 0) {
        // Follow the reflected ray through the wave slab; the first crest it enters ends it.
        float reach = SKYFILL_FAR;
        if (r.y <= 0.)
            reach = 0.;
        else {
            float top = min((c.level_m + A - p.y) / r.y, 200.);
            int steps = int(clamp(1. + 32. * top / c.wavelength_m, 8., 96.));
            float prev = 0.;
            for (int i = 1; i <= steps; i++) {
                float w = top * sq(float(i) / steps);
                if (w > e && p.y + w * r.y < lake_height(c, p.xz + w * r.xz, t)) {
                    // Clip to the near side of the crest, even when a subject is
                    // between its entry and the first sample below water.
                    for (int j = 0; j < 6; j++) {
                        float mid = .5 * (prev + w);
                        if (p.y + mid * r.y < lake_height(c, p.xz + mid * r.xz, t))
                            w = mid;
                        else
                            prev = mid;
                    }
                    reach = prev;
                    break;
                }
                prev = w;
            }
        }
        if (reach < SKYFILL_FAR)
            env = water;
        // Subjects nearer than that water, then fireflies, from the same origin.
        if (reach > 0. && s.reflection > 0.) {
            float hit = reach;
            float3 seen = skyfill_subjects(p, r, t, L, poses, hit, env);
            float3 glow = skyfill_emitter_glow(p, r, t, pixel_rad, hit, u);
            env = mix(env, seen, s.reflection) + s.reflection * min(glow, float3(s.limit));
        }
    } else
        env = mix(water, env, r.y > 0. ? skyfill_mask(r.y, m2.x) : 0.);
    float3 col = mix(body, env, F);

    // Sun glint: one microfacet lobe over the slopes too fine for the normal, shadowed like the body.
    float glint = sunVisibility * mix(1., sunlit, k);
    if (L.sun.y > 0. && glint > 0.) {
        float3 h = normalize(L.sun + v);
        float nh = max(dot(n, h), 1.e-4), c2 = nh * nh;
        float D = exp((c2 - 1.) / (c2 * m2.y)) / (PI * m2.y * c2 * c2);
        float G = skyfill_mask(dot(n, L.sun), m2.y) * skyfill_mask(dot(n, v), m2.y);
        col += c.glitter * SKYFILL_SUN_E * l * glint * L.sunColor * skyfill_fresnel(dot(v, h)) * D * G /
               (4. * max(dot(n, v), .01));
    }

    // Foam, as lake.surface draws it, darkened by contact occlusion.
    float2 pos = p.xz * .93 + float2(0, t * .29);
    float foam = fb(pos * 1.9, 3) + y * .68;
    float points = pow(sat(noise(pos * 9.)), 14.);
    col += c.foam * c.foam_color * (1. - k * ao) *
           (.035 * ss(.39, .79, foam) + (.29 + 2. * points) * ss(.69, .96, foam)) * (1. - .88 * l) * ss(84., 18., u);
    // Blend the subpixel horizon band into the camera sky. Keep the actual
    // receiver depth for visibility and the downstream atmosphere.
    return mix(scene_sky(L, d), col, ss(.0001, .0006, -d.y));
}
