// Original Aether Library geometry. Local metres, +Y up, pivot at zero.
namespace botany {
enum Species { Samara, Leaf, Grass, Daisy };
enum Part { Wing, Nut, Blade, Petiole, Stalk, Petal, Pollen, GrassBlade };

struct Plant {
    int species, quality, seed;
    float length_m, width_m, curl_rad, compliance;
};

struct Palette {
    float3 sheet, rib, core;
    float roughness, transmission;
};

struct Vertex {
    float3 p;
    float u, v; // longitudinal fraction, signed transverse fraction
    int part;
};

struct Frame { float3 p, x, y, z; };

// Rotate a cross section along an inextensible circular arc. The root
// tangent and both transverse axes remain fixed for every wind sample.
inline Frame axis(Plant c, float3 wind_mps, float u) {
    float3 X = float3(1,0,0), Y = float3(0,1,0), Z = float3(0,0,1);
    float3 turn = float3(wind_mps.x,0,wind_mps.z) * c.compliance;
    turn *= 1.0f / sqrt(1.0f + dot(turn,turn));
    turn.z += c.curl_rad;
    float k = length(turn);
    float s = c.length_m * u;
    if (k < 1e-6f) return Frame{Y*s,X,Y,Z};
    float3 h = turn / k;
    float a = k*u, sn = sin(a), sh = sin(a*.5f);
    float drop = 2*sh*sh;
    float3 delta = -drop*h - sn*Y;
    return Frame{(sn*Y + drop*h)*(c.length_m/k),
                 X + h.x*delta, (1-drop)*Y + sn*h, Z + h.z*delta};
}

// Patch zero is the axial sheet or stem. Secondary patches are closed
// seed and flower bodies, followed by eight spoon-shaped petals.
inline int patches(Plant c) {
    return c.species == Daisy ? 10 : (c.species == Samara ? 2 : 1);
}

inline bool roundPatch(Plant c, int patch) {
    return (c.species == Daisy && patch < 2) || (c.species == Samara && patch == 1);
}

inline int rows(Plant c, int patch) {
    if (patch == 0) return 8*c.quality;
    return patch == 1 ? 4*c.quality : 2*c.quality;
}

inline int columns(Plant c, int patch) {
    return roundPatch(c,patch) ? 6*c.quality : 2*c.quality;
}

inline Vertex point(Plant c, float3 wind, int patch, int i, int j) {
    int m = rows(c,patch), n = columns(c,patch);
    float t = float(i)/m, v = 2.0f*j/n - 1;
    float w = c.width_m;
    float pi = 3.14159265f;
    float phase = float((uint(c.seed)*2654435761u) >> 16)*(6.2831853f/65536);
    if (roundPatch(c,patch)) {
        float phi = j == n ? 0.0f : 2*pi*j/n;
        bool stem = patch == 0;
        bool nut = c.species == Samara;
        Frame f = axis(c,wind,stem ? t : (nut ? 0.0f : 1.0f));
        float radius = stem ? .027f*w*(1-.45f*t) :
            ((i == 0 || i == m) ? 0.0f : w*(nut ? .28f : .145f)*sin(pi*t));
        float axial = stem ? 0.0f : -cos(pi*t)*w*(nut ? .36f : .075f);
        float3 p = f.p + axial*f.y + radius*(cos(phi)*f.x + sin(phi)*(nut ? .72f : 1.0f)*f.z);
        return Vertex{p,t,v,stem ? Stalk : (nut ? Nut : Pollen)};
    }
    if (patch >= 2) {
        Frame f = axis(c,wind,1);
        float phi = phase + (patch-2)*pi*.25f;
        float3 radial = cos(phi)*f.x + sin(phi)*f.z;
        float3 lateral = -sin(phi)*f.x + cos(phi)*f.z;
        float span = .018f + .086f*sin(pi*t)*(.6f+.9f*t);
        float rise = .115f*t*t + .025f*v*v*t + .03f*t*sin(3*phi);
        return Vertex{f.p + w*((.08f+.42f*t)*radial + v*span*lateral + rise*f.y),t,v,Petal};
    }
    Frame f = axis(c,wind,t);
    float breadth, sweep = 0, ridge;
    int part = Blade;
    if (c.species == Samara) {
        // The thick leading spar sweeps out of the nut. The trailing
        // membrane broadens distally and rolls up at the rounded end.
        breadth = .055f + .46f*sqrt(t*(1-t)*4)*(.35f+.85f*t);
        sweep = -.27f*t + .32f*t*t + breadth - .055f;
        ridge = (.08f+.025f*sin(phase))*t*v + .075f*(1-v*v)*t;
        part = Wing;
    } else if (c.species == Leaf) {
        float u = max(0.0f,(t-.25f)/.75f);
        breadth = .024f*(1-u) + .49f*sin(pi*u)*(.78f+.48f*(1-u)) + .004f*u;
        ridge = -.09f*abs(v)*breadth + .14f*breadth*u*v*sin(phase+4*u);
        if (t <= .25f) part = Petiole;
    } else {
        part = GrassBlade;
        breadth = .5f*(1-.98f*t*t);
        ridge = breadth*(.27f*abs(v) + .45f*v*t*sin(phase));
    }
    return Vertex{f.p + w*((sweep+v*breadth)*f.x + ridge*f.z),t,v,part};
}

// Row-major quads, split on the same diagonal. Omit collapsed pole faces.
inline int faces(Plant c, int patch) {
    return 2*columns(c,patch)*(rows(c,patch) - (patch == 1 ? 1 : 0));
}

inline Vertex corner(Plant c, float3 wind, int patch, int face, int index) {
    int n = columns(c,patch);
    int slot = patch == 1 ? face+n : face;
    int i = slot/(2*n), j = slot%n;
    bool second = (slot/n)%2 != 0;
    // First triangle (00,10,01), second (11,01,10).
    int di = index == 1 ? 1 : 0, dj = index == 2 ? 1 : 0;
    Vertex p = point(c,wind,patch,i+(second ? 1-di : di),j+(second ? 1-dj : dj));
    if (c.species == Leaf && i >= rows(c,patch)/4) p.part = Blade;
    return p;
}
} // namespace botany
