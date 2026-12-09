"""GLSL シェーダー（OpenGL 3.3 core）。

宇宙は「近く」と「遠く」の差が極端に大きいので、すべてのシェーダーで
対数デプス（logarithmic depth）を使い、奥行きの精度不足によるちらつきを防ぐ。
座標は「カメラの位置を原点にした黄道座標（AU）」で渡す。
"""

LOGDEPTH_VS = """
uniform float u_logc;      // 距離のスケール（AU→km）
out float v_logz;
"""

LOGDEPTH_FS = """
uniform float u_fcoef;     // 1 / log2(far*u_logc + 1)
in float v_logz;
void writeDepth() { gl_FragDepth = log2(v_logz) * u_fcoef; }
"""


# ---------------------------------------------------------------- 大気（地上モード）
# 大気差: 空気で光が曲がり、地平線近くの天体は少し浮き上がって見える（地平線で約0.6°）。
# 大気による減光: 地平線に近いほど空気の層を長く通るので、暗く赤くなる。
ATM_VS = """
uniform vec3 u_atm_zen;    // 天頂（地上モードのとき）
uniform float u_atm;       // 1 = 大気の効果をつける
vec3 atmRefract(vec3 rel) {
    if (u_atm < 0.5) return rel;
    float L = length(rel);
    if (L <= 0.0) return rel;
    vec3 d = rel / L;
    float s = clamp(dot(d, u_atm_zen), -1.0, 1.0);
    float h = degrees(asin(s));
    if (h < -3.0) return rel;
    float hc = max(h, -1.5);
    float R = 1.02 / tan(radians(hc + 10.3 / (hc + 5.11))) / 60.0;   // Saemundsson の式 [度]
    R = clamp(R, 0.0, 0.75);
    vec3 perp = u_atm_zen - d * s;
    float pl = length(perp);
    if (pl < 1e-6) return rel;
    float r = radians(R);
    return (d * cos(r) + perp / pl * sin(r)) * L;
}
float atmAirmass(vec3 dir) {
    float s = max(dot(normalize(dir), u_atm_zen), -0.02);
    return 1.0 / (max(s, 0.0) + 0.025 * exp(-11.0 * max(s, 0.0)));        // 地平線で約40
}
// 赤・緑・青それぞれが通りぬける割合（青ほど弱まる）。太陽や月は、本当は地平線で千分の一ほどに
// なるが、画面では目が慣れるので、色は赤くしつつ明るさはゆるやかに落とす
vec3 atmTransmit(vec3 dir) {
    if (u_atm < 0.5) return vec3(1.0);
    float X = min(atmAirmass(dir), 30.0);
    vec3 t = exp(-(X - 1.0) * vec3(0.05, 0.08, 0.14));
    float m = max(t.r, 1e-4);
    return t / m * pow(m, 0.2);
}
"""

# ---------------------------------------------------------------- 球（惑星）
SPHERE_VS = """#version 330 core
layout(location=0) in vec3 a_pos;
layout(location=1) in vec2 a_uv;
uniform mat4 u_model;      // 天体の向き・大きさ・カメラからの位置
uniform mat4 u_viewproj;
""" + LOGDEPTH_VS + ATM_VS + """
out vec3 v_world;
out vec3 v_normal;
out vec2 v_uv;
out vec3 v_ext;
void main() {
    vec4 w = u_model * vec4(a_pos, 1.0);
    v_world = w.xyz;
    v_normal = normalize(mat3(u_model) * a_pos);
    v_uv = a_uv;
    v_ext = atmTransmit(w.xyz);
    gl_Position = u_viewproj * vec4(atmRefract(w.xyz), 1.0);
    v_logz = 1.0 + u_logc * gl_Position.w;
}
"""

SPHERE_FS = """#version 330 core
in vec3 v_world;
in vec3 v_normal;
in vec2 v_uv;
in vec3 v_ext;
""" + LOGDEPTH_FS + """
uniform sampler2D u_tex;
uniform sampler2D u_night;
uniform sampler2D u_clouds;
uniform int u_mode;          // 0=惑星, 1=太陽（自ら光る）, 2=地球（夜景・雲つき）
uniform int u_has_night;
uniform int u_has_clouds;
uniform vec3 u_sun;          // 太陽の位置（カメラ原点）
uniform vec3 u_shadow_c;     // 環の影を落とす天体（土星）の中心
uniform vec3 u_ring_n;       // 環の面の法線
uniform vec2 u_ring_r;       // 環の内径・外径（表示上の大きさ）
uniform int u_has_ring;
uniform vec4 u_occ;          // 日食・月食で太陽をかくす天体（xyz: 中心, w: 半径。w=0 なら無し）
uniform float u_sun_r;       // 太陽の半径
uniform int u_occ_red;       // 1 なら、かげの中を赤銅色にする（月食の月）
out vec4 frag;

// 太陽（半径 rs）が半径 ro の円にかくされる面積の割合（中心の間の角 d）
float overlapFrac(float rs, float ro, float d) {
    if (d >= rs + ro) return 0.0;
    if (d <= abs(ro - rs)) return ro >= rs ? 1.0 : (ro * ro) / (rs * rs);
    float a = rs * rs * acos(clamp((d * d + rs * rs - ro * ro) / (2.0 * d * rs), -1.0, 1.0));
    float b = ro * ro * acos(clamp((d * d + ro * ro - rs * rs) / (2.0 * d * ro), -1.0, 1.0));
    float c = 0.5 * sqrt(max(0.0, (-d + rs + ro) * (d + rs - ro) * (d - rs + ro) * (d + rs + ro)));
    return clamp((a + b - c) / (3.14159265 * rs * rs), 0.0, 1.0);
}

// この点から見て、太陽がどれだけ見えているか（1=全部、0=皆既）
float sunVisible(vec3 p) {
    if (u_occ.w <= 0.0) return 1.0;
    vec3 ds = u_sun - p;
    vec3 dobj = u_occ.xyz - p;
    float ls = length(ds);
    float lo = length(dobj);
    if (lo >= ls || lo <= u_occ.w) return 1.0;
    float rs = asin(min(1.0, u_sun_r / ls));
    float ro = asin(min(1.0, u_occ.w / lo));
    float d = atan(length(cross(ds, dobj)), dot(ds, dobj));
    return 1.0 - overlapFrac(rs, ro, d);
}

void main() {
    writeDepth();
    vec3 n = normalize(v_normal);
    vec3 base = texture(u_tex, v_uv).rgb;
    if (u_mode == 1) {
        vec3 toEye = normalize(-v_world);
        float limb = 0.55 + 0.45 * pow(max(dot(n, toEye), 0.0), 0.6);
        frag = vec4(base * 1.25 * limb * v_ext, 1.0);
        return;
    }
    vec3 l = normalize(u_sun - v_world);
    float ndl = dot(n, l);
    float diff = max(ndl, 0.0);
    // 土星の環が本体に落とす影
    if (u_has_ring == 1 && diff > 0.0) {
        float denom = dot(l, u_ring_n);
        if (abs(denom) > 1e-6) {
            float t = dot(u_shadow_c - v_world, u_ring_n) / denom;
            if (t > 0.0) {
                float r = length(v_world + l * t - u_shadow_c);
                if (r > u_ring_r.x && r < u_ring_r.y) diff *= 0.45;
            }
        }
    }
    vec3 col = base;
    if (u_mode == 2 && u_has_clouds == 1) {
        float c = texture(u_clouds, v_uv).r;
        col = mix(col, vec3(1.0), c * 0.85);
    }
    float vis = diff > 0.0 ? sunVisible(v_world) : 1.0;
    float umb = 0.0;
    if (u_occ_red == 1) {
        // 月食：目には、半影はあまり暗く感じず、本影のふちがくっきり見える（明るさの感じ方に合わせる）
        umb = 1.0 - smoothstep(0.0, 0.03, vis);
        vis = pow(vis, 0.35);
    }
    vec3 lit = col * (0.025 + 1.05 * diff * vis);
    if (u_occ_red == 1) {
        // 皆既月食の月が赤く見えるのは、地球の大気で曲げられた赤い光が影の中に届くから
        lit += col * vec3(0.30, 0.09, 0.03) * diff * umb;
    }
    col = lit;
    if (u_mode == 2 && u_has_night == 1) {
        float dark = 1.0 - smoothstep(-0.15, 0.05, ndl);
        col += texture(u_night, v_uv).rgb * dark * 0.9;
    }
    frag = vec4(col * v_ext, 1.0);
}
"""

# ---------------------------------------------------------------- 環
RING_VS = """#version 330 core
layout(location=0) in vec3 a_pos;     // xy: 単位円上の位置, z: 0=内側 1=外側
uniform mat4 u_model;
uniform mat4 u_viewproj;
uniform vec2 u_radii;                 // 内径・外径（モデル単位=天体半径）
""" + LOGDEPTH_VS + """
out vec3 v_world;
out float v_t;
void main() {
    float r = mix(u_radii.x, u_radii.y, a_pos.z);
    vec4 w = u_model * vec4(a_pos.xy * r, 0.0, 1.0);
    v_world = w.xyz;
    v_t = a_pos.z;
    gl_Position = u_viewproj * w;
    v_logz = 1.0 + u_logc * gl_Position.w;
}
"""

RING_FS = """#version 330 core
in vec3 v_world;
in float v_t;
""" + LOGDEPTH_FS + """
uniform sampler2D u_tex;
uniform vec3 u_sun;
uniform vec3 u_center;      // 土星の中心（カメラ原点）
uniform float u_planet_r;   // 土星の表示半径
out vec4 frag;
void main() {
    writeDepth();
    vec4 c = texture(u_tex, vec2(v_t, 0.5));
    // 土星本体の影
    vec3 l = normalize(u_sun - v_world);
    vec3 oc = v_world - u_center;
    float b = dot(oc, l);
    float cc = dot(oc, oc) - u_planet_r * u_planet_r;
    float shade = 1.0;
    if (b < 0.0 && b * b - cc > 0.0) shade = 0.08;
    frag = vec4(c.rgb * (0.15 + 0.85 * shade), c.a);
}
"""

# ---------------------------------------------------------------- 線（軌道）
LINE_VS = """#version 330 core
layout(location=0) in vec3 a_pos;
uniform vec3 u_offset;     // 軌道の中心（カメラ原点）
uniform float u_scale;
uniform mat4 u_viewproj;
""" + LOGDEPTH_VS + ATM_VS + """
void main() {
    gl_Position = u_viewproj * vec4(atmRefract(u_offset + a_pos * u_scale), 1.0);
    v_logz = 1.0 + u_logc * gl_Position.w;
}
"""

LINE_FS = """#version 330 core
""" + LOGDEPTH_FS + """
uniform vec4 u_color;
out vec4 frag;
void main() {
    writeDepth();
    frag = u_color;
}
"""

# ---------------------------------------------------------------- 太陽の光芒
GLOW_VS = """#version 330 core
layout(location=0) in vec2 a_corner;
uniform vec2 u_center;     // 画面上の中心（NDC）
uniform vec2 u_size;       // 半径（NDC）
out vec2 v_p;
void main() {
    v_p = a_corner;
    gl_Position = vec4(u_center + a_corner * u_size, 0.0, 1.0);
}
"""

GLOW_FS = """#version 330 core
in vec2 v_p;
uniform float u_depth;
uniform vec3 u_color;
uniform float u_core;      // 光芒全体に対する太陽本体の大きさ
out vec4 frag;
void main() {
    gl_FragDepth = u_depth;
    float r = length(v_p);
    if (r > 1.0) discard;
    float g = exp(-6.0 * max(r - u_core, 0.0) / max(1.0 - u_core, 1e-3)) * (1.0 - r);
    frag = vec4(u_color * g, 1.0);
}
"""

# ---------------------------------------------------------------- 恒星
STAR_VS = """#version 330 core
layout(location=0) in vec3 a_pos;     // 太陽中心の位置 [AU]
layout(location=1) in float a_mag;    // 地球（太陽）から見た等級
layout(location=2) in float a_dist;   // 太陽からの距離 [AU]
layout(location=3) in vec3 a_rgb;
uniform vec3 u_eye;                   // カメラの位置（太陽中心）[AU]
uniform mat4 u_viewproj;
uniform float u_limit;                // 見える限界の等級
uniform float u_px;                   // 画面の拡大率（高解像度画面用）
uniform float u_gain;                 // 星の明るさの調整
uniform int u_hide_unknown;           // 距離不明の星を隠す（太陽系から遠く離れたとき）
uniform float u_near;                 // これより近い星は描かない（よその惑星系を見ているとき。位置の誤差が大きいので）
""" + ATM_VS + """
out vec3 v_col;
void main() {
    vec3 rel = a_pos - u_eye;
    float d = max(length(rel), 1e-6);
    if ((u_hide_unknown == 1 && a_dist > 1.5e10) || d < u_near) {
        gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
        gl_PointSize = 0.0;
        v_col = vec3(0.0);
        return;
    }
    // カメラの位置から見た等級（遠ざかれば暗く、近づけば明るく）
    float m = a_mag + 5.0 * log(d / a_dist) / log(10.0);
    vec3 ext = vec3(1.0);
    if (u_atm > 0.5) {                        // 地平線に近いほど暗く、赤く
        float X = atmAirmass(rel);
        m += 0.22 * (X - 1.0);
        ext = exp(-(X - 1.0) * vec3(0.0, 0.06, 0.16));
    }
    float li = -0.4 * (m - u_limit);          // log10(明るさ / 限界の明るさ)
    if (li < 0.0) {
        gl_Position = vec4(2.0, 2.0, 2.0, 1.0);   // 画面の外へ（描かない）
        gl_PointSize = 0.0;
        v_col = vec3(0.0);
        return;
    }
    // 星は方向だけが大事なので、一定の距離に置いて描く
    gl_Position = u_viewproj * vec4(atmRefract(rel / d * 1000.0), 1.0);
    gl_PointSize = clamp(2.0 + 2.2 * li, 2.0, 16.0) * u_px;
    float a = clamp(0.30 + 0.35 * li, 0.25, 1.4) * u_gain;
    v_col = a_rgb * a * ext;
}
"""

STAR_FS = """#version 330 core
in vec3 v_col;
out vec4 frag;
void main() {
    vec2 p = gl_PointCoord * 2.0 - 1.0;
    float r2 = dot(p, p);
    if (r2 > 1.0) discard;
    float k = exp(-r2 * 4.0) + 0.3 * exp(-r2 * 1.2);
    frag = vec4(v_col * k, 1.0);
}
"""

# ---------------------------------------------------------------- 銀河（粒子）
GALAXY_VS = """#version 330 core
layout(location=0) in vec3 a_pos;     // 銀河の局所座標 [kpc]
layout(location=1) in float a_size;   // 粒子の大きさ [kpc]
layout(location=2) in float a_w;      // 明るさの重み
layout(location=3) in vec3 a_rgb;
uniform vec3 u_center;                // 銀河中心（カメラ原点）[AU]
uniform mat3 u_rot;                   // 銀河の向き × (AU/kpc)
uniform float u_kpc;                  // 1 kpc [AU]
uniform mat4 u_viewproj;
uniform float u_focal;                // 距離1で1単位の物が何ピクセルか
uniform float u_k;                    // 銀河ごとの明るさの係数（表面輝度が一定になるように決めたもの）
uniform float u_fade;
uniform float u_boost;               // 小さく見える銀河を見やすくするための増光
uniform float u_floor;               // 銀河全体が数ピクセルしかないときの最低限の明るさ
uniform float u_px;
uniform float u_near;                 // これより近い粒は薄くする [kpc]（天の川銀河の中にいるとき）
out vec3 v_col;
void main() {
    vec3 w = u_center + u_rot * a_pos;
    float d = max(length(w), 1.0);
    gl_Position = u_viewproj * vec4(w / d * 1000.0, 1.0);
    // 本来の見かけの大きさ tp。1ピクセルより小さい粒子は、光の量を保ったまま暗くする
    float tp = a_size * u_kpc / d * u_focal;
    float px = clamp(tp, 1.0, 40.0);
    float r = min(tp, 40.0) / px;
    gl_PointSize = px * u_px;
    float s = a_w * u_k * r * r * u_fade * u_boost;
    s = a_w > 0.0 ? max(min(s, 3.0), a_w * u_floor * u_fade) : max(s, -1.5);   // 負の重みは光をさえぎるちり
    if (u_near > 0.0) s *= smoothstep(0.35 * u_near, u_near, d / u_kpc);
    v_col = a_rgb * s;
}
"""

GALAXY_FS = """#version 330 core
in vec3 v_col;
out vec4 frag;
void main() {
    vec2 p = gl_PointCoord * 2.0 - 1.0;
    float r2 = dot(p, p);
    if (r2 > 1.0) discard;
    frag = vec4(v_col * exp(-r2 * 3.0), 1.0);
}
"""

# ---------------------------------------------------------------- 銀河カタログ（四角形で描く）
GCAT_VS = """#version 330 core
layout(location=0) in vec2 a_corner;
layout(location=1) in vec3 a_center;  // 太陽中心 [AU]
layout(location=2) in vec3 a_ax1;     // 長軸方向 × 半径 [AU]
layout(location=3) in vec3 a_ax2;     // 円盤内のもう一つの軸 × 半径 [AU]
layout(location=4) in float a_mode;   // 0渦巻 1レンズ状 2中心のふくらみ 3楕円 4不規則
layout(location=5) in vec3 a_rgb;
layout(location=6) in float a_seed;
layout(location=7) in float a_flat;
uniform vec3 u_eye;
uniform mat4 u_viewproj;
uniform vec3 u_right;
uniform vec3 u_up;
uniform float u_focal;
uniform float u_gain;
uniform float u_web;   // 宇宙の大規模構造を見る距離では 1：点を大きく明るくして、網の目を見やすく
out vec2 v_uv;
out vec3 v_col;
flat out int v_mode;
out float v_seed;
void main() {
    vec3 c = a_center - u_eye;
    float d = max(length(c), 1.0);
    float R = length(a_ax1);
    float rpx = R / d * u_focal;
    // 小さすぎて見えない銀河は、少し大きく描いて暗くする（光の点として見えるように）
    float s = max(1.0, (2.5 + 1.5 * u_web) / max(rpx, 1e-6));
    vec3 off;
    int mode = int(a_mode + 0.5);
    if (mode == 2 || mode == 3) {
        off = (a_corner.x * u_right + a_corner.y * u_up * a_flat) * R;
    } else {
        off = a_corner.x * a_ax1 + a_corner.y * a_ax2;
    }
    gl_Position = u_viewproj * vec4(c + off * s, 1.0);
    v_uv = a_corner;
    v_mode = mode;
    v_seed = a_seed;
    // 遠くから見るときは、近い銀河を少し黄色く、遠い銀河を青白くして、奥行きがわかるように
    vec3 tint = mix(vec3(1.0), mix(vec3(1.15, 0.95, 0.7), vec3(0.65, 0.8, 1.2), smoothstep(0.0, 2.0e13, length(a_center))), u_web);
    v_col = a_rgb * tint * u_gain * max(pow(s, -0.9), 0.8) * (1.0 + 0.6 * u_web);
}
"""

GCAT_FS = """#version 330 core
in vec2 v_uv;
in vec3 v_col;
flat in int v_mode;
in float v_seed;
out vec4 frag;
void main() {
    float r = length(v_uv);
    if (r > 1.4) discard;
    float edge = smoothstep(1.4, 0.9, r);
    float val;
    if (v_mode == 0) {
        float th = atan(v_uv.y, v_uv.x);
        float arms = pow(0.5 + 0.5 * cos(2.0 * th - log(r + 0.03) * 4.5 + v_seed), 2.0);
        val = exp(-r * 3.0) * (0.25 + 1.1 * arms);
    } else if (v_mode == 1) {
        val = exp(-r * 3.5);
    } else if (v_mode == 4) {
        val = exp(-r * 2.2) * (0.7 + 0.3 * sin(v_uv.x * 7.0 + v_seed) * sin(v_uv.y * 5.0 + v_seed * 1.3));
    } else if (v_mode == 2) {
        val = exp(-r * r * 10.0) * 0.9;
    } else {
        val = exp(-r * r * 4.0);
    }
    frag = vec4(v_col * val * edge, 1.0);
}
"""

# ---------------------------------------------------------------- 地上モードの空と地面（画面全体に描く）
SKY_VS = """#version 330 core
layout(location=0) in vec2 a_corner;
out vec2 v_ndc;
void main() {
    v_ndc = a_corner;
    gl_Position = vec4(a_corner, 0.0, 1.0);
}
"""

SKY_FS = """#version 330 core
in vec2 v_ndc;
uniform vec3 u_fwd;
uniform vec3 u_right;
uniform vec3 u_up;
uniform float u_tx;        // tan(視野/2) × 縦横比
uniform float u_ty;        // tan(視野/2)
uniform vec3 u_zen;        // 天頂
uniform vec3 u_sun;        // 太陽の方向
uniform float u_sunalt;    // 太陽の高度 [度]
uniform float u_sunlight;  // 日食のとき、太陽が見えている割合で空を暗くする（0〜1）
uniform float u_lp;        // 光害の強さ（0〜1）
uniform int u_mode;        // 0=空, 1=地面
uniform float u_air;       // 空気の濃さ（1 = 地上、0 = 宇宙）。高く昇るほど空が暗くなる
uniform int u_planet;      // 0 = 地球, 1 = 火星, 2 = タイタン
uniform float u_dip;       // 高いところでは地平線が下がる（その角度の sin、0 以下）
uniform float u_ecl;       // 皆既日食の深さ（0〜1）。まわりの地平線だけ、影の外の明るい空が見える
out vec4 frag;
void main() {
    vec3 ray = normalize(u_fwd + v_ndc.x * u_tx * u_right + v_ndc.y * u_ty * u_up);
    float alt = dot(ray, u_zen) - u_dip;
    float day = smoothstep(-6.0, 8.0, u_sunalt) * u_sunlight;
    float twi = smoothstep(-18.0, -3.0, u_sunalt);
    if (u_mode == 1) {
        if (alt >= 0.0) discard;
        vec3 g = mix(vec3(0.012, 0.016, 0.012), vec3(0.16, 0.20, 0.12), day);
        g += vec3(0.05, 0.03, 0.02) * twi * (1.0 - day);
        // 地平線のすぐ下を少し明るく（地平線が分かるように）
        g += vec3(0.06, 0.07, 0.06) * exp(alt * 60.0) * (0.3 + 0.7 * twi);
        frag = vec4(g, 1.0);
        return;
    }
    if (alt < -0.02) discard;
    float a = max(alt, 0.0);
    // 見る向きの空気の厚さ（大気路程）。地平線に近いほど厚い
    float X = 1.0 / (a + 0.025 * exp(-11.0 * a));
    // 太陽の光が空気を通りぬけてくる色（太陽が低いほど赤い）
    float ss = max(sin(radians(u_sunalt)), 0.0);
    float Xs = 1.0 / (ss + 0.025 * exp(-11.0 * ss));
    vec3 sunTint = exp(-Xs * vec3(0.12, 0.20, 0.36));
    sunTint /= max(max(sunTint.r, sunTint.g), max(sunTint.b, 1e-3));      // 色だけ（明るさは別に）
    vec3 sunh = normalize(u_sun - u_zen * dot(u_sun, u_zen) + vec3(1e-6));
    vec3 rayh = normalize(ray - u_zen * alt + vec3(1e-6));
    float toward = max(dot(rayh, sunh), 0.0);       // 太陽の方位に近いほど 1
    float away = max(-dot(rayh, sunh), 0.0);        // 太陽と反対の方位に近いほど 1
    float near = max(dot(ray, u_sun), 0.0);

    // 昼の青空: 天頂は濃い青、地平線に近いほど白っぽく明るい
    vec3 zenithBlue = vec3(0.16, 0.36, 0.80);
    vec3 horizonWhite = vec3(0.70, 0.80, 0.92);
    vec3 dayCol = mix(zenithBlue, horizonWhite, 1.0 - exp(-0.35 * (X - 1.0)));
    dayCol *= mix(sunTint, vec3(1.0), 0.55);
    // 太陽のまわりの明るいところ（光が細かいちりで前に散る）
    dayCol += vec3(1.0, 0.92, 0.8) * sunTint * (pow(near, 400.0) * 1.2 + pow(near, 12.0) * 0.25);
    float dayk = smoothstep(-3.0, 8.0, u_sunalt) * u_sunlight;

    // 薄明（太陽が地平線の下 0〜18°）: 天頂は深い青、太陽の側の地平線は橙〜黄
    float tw = smoothstep(-18.0, -2.0, u_sunalt);
    vec3 twiCol = mix(vec3(0.012, 0.02, 0.06), vec3(0.06, 0.10, 0.24), tw) * (0.4 + 0.6 * exp(-a * 2.0));
    // 市民薄明（太陽 0〜-6°）のころは、まだ空が明るい青
    twiCol = mix(twiCol, vec3(0.16, 0.26, 0.50) * (0.7 + 0.3 * exp(-a * 2.0)), smoothstep(-7.0, 0.0, u_sunalt));
    float glowH = exp(-a * 7.0) * pow(toward, 2.0);
    twiCol += vec3(1.0, 0.42, 0.12) * glowH * smoothstep(-14.0, -3.0, u_sunalt) * 0.75;
    twiCol += vec3(1.0, 0.75, 0.35) * exp(-a * 14.0) * pow(toward, 6.0) * smoothstep(-8.0, -1.0, u_sunalt) * 0.6;
    // マジックアワー：オレンジの地平線と青い空のあいだに、黄色い帯
    twiCol += vec3(0.95, 0.78, 0.38) * exp(-a * 4.5) * pow(toward, 1.3) * smoothstep(-9.0, -1.5, u_sunalt) * (1.0 - smoothstep(-0.5, 4.0, u_sunalt)) * 0.22;
    // 「紫の光」：日の入り後しばらく、太陽の上 20°くらいの空がほんのりピンク〜紫に
    twiCol += vec3(0.30, 0.10, 0.28) * exp(-pow((a - 0.33) / 0.16, 2.0)) * pow(toward, 1.2) * smoothstep(-7.5, -3.0, u_sunalt) * (1.0 - smoothstep(-2.0, 0.5, u_sunalt)) * 0.55;
    // ブルーアワー（太陽 -4°〜-8°）：空全体が深い青に
    twiCol = mix(twiCol, twiCol * vec3(0.75, 0.9, 1.35), exp(-pow((u_sunalt + 6.0) / 2.5, 2.0)) * (1.0 - glowH));
    // 太陽と反対側: 地平線のすぐ上に地球の影（暗い青）、その上にピンクの帯（ビーナスの帯）
    float belt = smoothstep(-7.0, -1.0, u_sunalt) * (1.0 - smoothstep(1.0, 6.0, u_sunalt));
    float shadow = (1.0 - smoothstep(0.0, 0.07, a)) * away;
    float pink = exp(-pow((a - 0.13) / 0.07, 2.0)) * away;

    vec3 col = mix(twiCol, dayCol, dayk);
    col += vec3(0.32, 0.14, 0.20) * pink * belt;
    col = mix(col, col * vec3(0.55, 0.62, 0.85), shadow * belt);
    // 日の出・日の入りのころ、太陽の側の地平線を赤く
    float low = 1.0 - smoothstep(-2.0, 10.0, u_sunalt);
    col += vec3(1.0, 0.38, 0.10) * exp(-a * 9.0) * pow(toward, 3.0) * low * smoothstep(-6.0, 0.0, u_sunalt) * 0.7 * u_sunlight;
    // 夜空のかすかな明るさ（大気光）
    col += vec3(0.004, 0.006, 0.009) * exp(-a * 4.0);
    // 光害: 街の明かりが空気で散らされて、地平線ほど明るい橙色に（昼は青空に埋もれる）
    float lpk = u_lp * (1.0 - dayk);
    col += vec3(0.16, 0.11, 0.065) * lpk * (0.3 + 0.7 * exp(-a * 3.0));
    if (u_planet == 1) {
        // 火星の空: 昼は細かいちりで黄土色（バタースコッチ色）。太陽のまわりは青白く、夕焼けは青い
        vec3 mDay = mix(vec3(0.40, 0.27, 0.17), vec3(0.78, 0.60, 0.42), 1.0 - exp(-0.35 * (X - 1.0)));
        float lowM = 1.0 - smoothstep(0.0, 25.0, u_sunalt);
        mDay += vec3(0.30, 0.50, 0.95) * (pow(near, 30.0) * 0.9 + pow(near, 6.0) * 0.25) * (0.4 + 0.6 * lowM);
        mDay += vec3(1.0, 0.95, 0.85) * pow(near, 400.0);
        vec3 mTwi = vec3(0.22, 0.40, 0.85) * pow(near, 4.0) * smoothstep(-16.0, -1.0, u_sunalt) * 0.55;
        mTwi += vec3(0.004, 0.0035, 0.004) * exp(-a * 4.0);
        col = mix(mTwi, mDay, smoothstep(-4.0, 10.0, u_sunalt) * u_sunlight);
    }
    if (u_planet == 2) {
        // タイタンの空: 厚いオレンジ色のもや。昼もうす暗く、太陽はぼんやりした明るみになる
        vec3 tDay = mix(vec3(0.30, 0.16, 0.05), vec3(0.52, 0.32, 0.12), 1.0 - exp(-0.5 * (X - 1.0)));
        tDay += vec3(0.45, 0.30, 0.12) * pow(near, 8.0) * 0.6;
        vec3 tTwi = vec3(0.05, 0.025, 0.01) * exp(-a * 2.0);
        col = mix(tTwi, tDay, smoothstep(-8.0, 8.0, u_sunalt) * u_sunlight);
    }
    // 皆既日食：月の影の外は明るいので、地平線ぐるりが夕焼けのように光る
    if (u_ecl > 0.0 && u_planet == 0) {
        float band = exp(-max(alt, 0.0) * 14.0) * smoothstep(-0.02, 0.01, alt);
        col += vec3(1.0, 0.62, 0.32) * band * u_ecl * 0.32 + vec3(0.25, 0.32, 0.45) * exp(-max(alt, 0.0) * 4.0) * u_ecl * 0.05;
    }
    // 空気がうすくなると、青空 → 藍色 → 黒い宇宙へ（青い光ほど最後まで残る）
    col *= vec3(pow(u_air, 1.25), pow(u_air, 1.1), u_air);
    // 明るすぎるところ（夕日のそば）は、色合いを保ったまま明るさだけおさえる
    //（そのままだと赤・緑の両方が頭打ちになって、夕焼けが白っぽい黄色にとんでしまう）
    float Lm = max(col.r, max(col.g, col.b));
    if (Lm > 0.72) col *= (0.72 + 0.13 * (1.0 - exp(-(Lm - 0.72) / 0.13))) / Lm;   // 太陽の円盤より明るくならないように
    // 空のなめらかな色の段（しま模様）が見えないよう、ごく小さなざらつきを足す
    col += (fract(sin(dot(gl_FragCoord.xy, vec2(12.9898, 78.233))) * 43758.5453) - 0.5) / 255.0;
    frag = vec4(col, 1.0);
}
"""

# ---------------------------------------------------------------- クエーサー（点）
QSO_VS = """#version 330 core
layout(location=0) in vec3 a_pos;     // 太陽中心 [AU]
layout(location=1) in vec3 a_rgb;
uniform vec3 u_eye;
uniform mat4 u_viewproj;
uniform float u_gain;
uniform float u_px;
out vec3 v_col;
void main() {
    vec3 rel = a_pos - u_eye;
    float d = max(length(rel), 1.0);
    gl_Position = u_viewproj * vec4(rel / d * 1000.0, 1.0);
    gl_PointSize = 2.0 * u_px;
    v_col = a_rgb * u_gain;
}
"""

QSO_FS = """#version 330 core
in vec3 v_col;
out vec4 frag;
void main() {
    vec2 p = gl_PointCoord * 2.0 - 1.0;
    float r2 = dot(p, p);
    if (r2 > 1.0) discard;
    frag = vec4(v_col * exp(-r2 * 2.0), 1.0);
}
"""

# ---------------------------------------------------------------- 宇宙マイクロ波背景放射の球
CMB_VS = """#version 330 core
layout(location=0) in vec3 a_pos;
layout(location=1) in vec2 a_uv;
uniform mat4 u_model;
uniform mat4 u_viewproj;
out vec2 v_uv;
out vec3 v_dir;
void main() {
    vec4 w = u_model * vec4(a_pos, 1.0);
    v_uv = a_uv;
    v_dir = w.xyz;
    gl_Position = u_viewproj * w;
}
"""

CMB_FS = """#version 330 core
in vec2 v_uv;
in vec3 v_dir;
uniform sampler2D u_tex;
uniform float u_alpha;
out vec4 frag;
void main() {
    frag = vec4(texture(u_tex, v_uv).rgb * u_alpha, 1.0);
}
"""

# ---------------------------------------------------------------- たくさんの小惑星（位置はここで計算する）
MP_VS = """#version 330 core
layout(location=0) in vec3 a_p;      // 軌道面の向き（近日点の方向）
layout(location=1) in vec3 a_q;
layout(location=2) in vec4 a_el;     // a [AU], e, 基準日の平均近点角 [rad], 平均運動 [rad/日]
layout(location=3) in vec3 a_col;
layout(location=4) in float a_kind;
uniform float u_far_gain;            // 遠くから見たときの、外側の天体（ケンタウルス族・外縁天体）の明るさ
uniform float u_dt;                  // 基準日からの日数
uniform vec3 u_sun;                  // カメラから見た太陽の位置
uniform mat4 u_viewproj;
uniform float u_gain;
uniform float u_px;
""" + LOGDEPTH_VS + """
out vec3 v_col;
out float v_size;
void main() {
    float e = a_el.y;
    float M = mod(a_el.z + a_el.w * u_dt, 6.28318531);
    float E = e > 0.8 ? 3.14159265 : M + e * sin(M);
    for (int k = 0; k < 10; k++) {
        E -= (E - e * sin(E) - M) / (1.0 - e * cos(E));
    }
    float xp = a_el.x * (cos(E) - e);
    float yp = a_el.x * sqrt(max(0.0, 1.0 - e * e)) * sin(E);
    vec3 rel = u_sun + a_p * xp + a_q * yp;
    gl_Position = u_viewproj * vec4(rel, 1.0);
    v_logz = 1.0 + u_logc * gl_Position.w;
    // 明るすぎる点は、色を保ったまま点を大きくする（白飛びさせずに目立たせる）
    float g = u_gain;
    if (a_kind > 3.5 && a_kind < 5.5) g = max(g, u_far_gain);
    vec3 c = a_col * g;
    float m = max(c.r, max(c.g, c.b));
    float size = 1.6;
    if (m > 1.0) {
        size *= min(3.0, sqrt(m));
        c /= m;
    }
    gl_PointSize = size * u_px;
    v_size = size;
    v_col = c;
}
"""

MP_FS = """#version 330 core
""" + LOGDEPTH_FS + """
in vec3 v_col;
in float v_size;
out vec4 frag;
void main() {
    writeDepth();
    if (v_size > 2.0) {
        vec2 q = gl_PointCoord * 2.0 - 1.0;
        float r2 = dot(q, q);
        if (r2 > 1.0) discard;
        frag = vec4(v_col * (1.0 - r2 * 0.6), 1.0);
    } else {
        frag = vec4(v_col, 1.0);
    }
}
"""

# ---------------------------------------------------------------- 星雲・星団（模式図の粒）
NEB_VS = """#version 330 core
layout(location=0) in vec3 a_pos;    // 天体の中心からの位置 [AU]
layout(location=1) in vec3 a_col;
layout(location=2) in float a_size;  // 粒の大きさ（半径）[AU]。0 は星
uniform vec3 u_center;               // カメラから見た天体の中心
uniform mat4 u_viewproj;
uniform float u_focal;               // 距離 1 で 1 AU が何ピクセルか
uniform float u_px;
uniform float u_star_gain;
uniform float u_haze_gain;
""" + LOGDEPTH_VS + """
out vec3 v_col;
out float v_haze;
void main() {
    vec3 rel = u_center + a_pos;
    gl_Position = u_viewproj * vec4(rel, 1.0);
    v_logz = 1.0 + u_logc * gl_Position.w;
    float w = max(gl_Position.w, 1e-9);
    if (a_size > 0.0) {
        float px = a_size / w * u_focal;
        float s = clamp(px, 1.5, 300.0);
        float k = (px < 1.5) ? (px * px) / (s * s) : 1.0;     // 小さすぎるときは、明るさの合計を保って暗くする
        if (px > 300.0) k = 300.0 / px;                       // 近づきすぎたら薄くする
        gl_PointSize = s * u_px;
        v_col = a_col * u_haze_gain * k;
        v_haze = 1.0;
    } else {
        gl_PointSize = 2.2 * u_px;
        v_col = a_col * u_star_gain * 2.5;
        v_haze = 0.0;
    }
}
"""

NEB_FS = """#version 330 core
""" + LOGDEPTH_FS + """
in vec3 v_col;
in float v_haze;
out vec4 frag;
void main() {
    writeDepth();
    vec2 q = gl_PointCoord * 2.0 - 1.0;
    float r2 = dot(q, q);
    if (r2 > 1.0) discard;
    float g = v_haze > 0.5 ? exp(-4.0 * r2) * (1.0 - r2) : exp(-3.0 * r2);
    frag = vec4(v_col * g, 1.0);
}
"""


# ---------------------------------------------------------------- 明るさの圧縮（星雲・銀河）
# 星雲や銀河の粒は、浮動小数点の画面に光をそのまま足し合わせてから、明るいところほどゆるやかに
# 明るくなるように圧縮して元の画面に重ねる。こうすると、粒が重なる中心部が真っ白につぶれない。
TONE_VS = """#version 330 core
layout(location=0) in vec2 a_pos;
out vec2 v_uv;
void main() {
    v_uv = a_pos * 0.5 + 0.5;
    gl_Position = vec4(a_pos, 0.0, 1.0);
}
"""

TONE_FS = """#version 330 core
in vec2 v_uv;
uniform sampler2D u_tex;
uniform float u_exp;
out vec4 frag;
void main() {
    vec3 c = max(texture(u_tex, v_uv).rgb, 0.0) * u_exp;    // ちりの粒で負になったところは 0 に
    float L = max(max(c.r, c.g), c.b);
    if (L < 1e-5) discard;
    float m = 1.0 - exp(-L);
    vec3 o = c * (m / L);                                  // 色合いを保ったまま明るさだけ圧縮
    o = mix(o, vec3(m), 0.45 * smoothstep(1.5, 8.0, L));   // とても明るいところは白っぽく
    frag = vec4(o, 1.0);
}
"""


# ---------------------------------------------------------------- 星雲・銀河の写真（地球から見た向きの板）
PHOTO_VS = """#version 330 core
layout(location=0) in vec2 a_c;       // 板の角 [-1, 1]
uniform vec3 u_center;                // 天体の中心（カメラ原点、縮めた座標）
uniform vec3 u_ax1;                   // 写真の右向き（西）× 半分の幅
uniform vec3 u_ax2;                   // 写真の上向き（北）× 半分の高さ
uniform mat4 u_viewproj;
out vec2 v_c;
void main() {
    v_c = a_c;
    gl_Position = u_viewproj * vec4(u_center + a_c.x * u_ax1 + a_c.y * u_ax2, 1.0);
}
"""

PHOTO_FS = """#version 330 core
in vec2 v_c;
uniform sampler2D u_tex;
uniform float u_gain;
uniform float u_flip;
out vec4 frag;
void main() {
    float r = length(v_c);
    float m = 1.0 - smoothstep(0.62, 0.98, r);            // まわりはなめらかに消す
    if (m <= 0.0) discard;
    vec2 uv = vec2(v_c.x * 0.5 + 0.5, u_flip > 0.5 ? 0.5 - v_c.y * 0.5 : v_c.y * 0.5 + 0.5);
    frag = vec4(texture(u_tex, uv).rgb * (u_gain * m), 1.0);
}
"""


# ---------------------------------------------------------------- 天の川の全天写真（太陽系の近くから見た空）
MWSKY_VS = """#version 330 core
layout(location=0) in vec2 a_pos;
out vec2 v_ndc;
void main() {
    v_ndc = a_pos;
    gl_Position = vec4(a_pos, 0.0, 1.0);
}
"""

MWSKY_FS = """#version 330 core
in vec2 v_ndc;
uniform mat4 u_inv;          // 画面 → 方向（カメラ原点の座標）
uniform mat3 u_ecl2eq;       // 黄道座標 → 赤道座標
uniform sampler2D u_tex;     // 正距円筒図（横 = 赤経、縦 = 赤緯 +90 → -90）
uniform float u_gain;
uniform vec3 u_atm_zen;      // 天頂（黄道座標）
uniform float u_atm;
out vec4 frag;
const float PI = 3.14159265358979;
void main() {
    vec4 p = u_inv * vec4(v_ndc, 0.0, 1.0);
    vec3 de = normalize(p.xyz / p.w);
    vec3 ext = vec3(1.0);
    if (u_atm > 0.5) {
        // 見えている向き → 本当の向き（大気差のぶん下げる。Bennett の式）
        float s = clamp(dot(de, u_atm_zen), -1.0, 1.0);
        float h = degrees(asin(s));
        float hc = max(h, -1.0);
        float R = clamp(1.0 / tan(radians(hc + 7.31 / (hc + 4.4))) / 60.0, 0.0, 0.75);
        vec3 perp = u_atm_zen - de * s;
        float pl = length(perp);
        if (pl > 1e-6) de = normalize(de * cos(radians(R)) - perp / pl * sin(radians(R)));
        float sh = max(s, 0.0);
        float X = 1.0 / (sh + 0.025 * exp(-11.0 * sh));
        ext = exp(-(X - 1.0) * vec3(0.18, 0.24, 0.40));
    }
    vec3 d = normalize(u_ecl2eq * de);
    float ra = atan(d.y, d.x);                       // -π〜π
    float u1 = ra / (2.0 * PI);
    float u0 = fract(u1);                            // 0〜1（赤経 0h で切れ目）
    float v = acos(clamp(d.z, -1.0, 1.0)) / PI;      // 0 = 北極
    // 赤経 0h の切れ目で、ミップマップがおかしくならないように微分を選ぶ
    vec2 dx0 = vec2(dFdx(u0), dFdx(v)), dy0 = vec2(dFdy(u0), dFdy(v));
    vec2 dx1 = vec2(dFdx(u1), dFdx(v)), dy1 = vec2(dFdy(u1), dFdy(v));
    bool use1 = abs(dx1.x) + abs(dy1.x) < abs(dx0.x) + abs(dy0.x);
    vec3 c = textureGrad(u_tex, vec2(u0, v), use1 ? dx1 : dx0, use1 ? dy1 : dy0).rgb;
    frag = vec4(c * u_gain * ext, 1.0);
}
"""


# ---------------------------------------------------------------- 地上の風景（正距円筒図の画像）
LAND_FS = """#version 330 core
in vec2 v_ndc;
uniform vec3 u_fwd;
uniform vec3 u_right;
uniform vec3 u_up;
uniform float u_tx;
uniform float u_ty;
uniform vec3 u_zen;
uniform vec3 u_north;
uniform vec3 u_east;
uniform sampler2D u_tex;     // 風景（空は透明）
uniform sampler2D u_emit;    // 夜に光るところ（街の明かり）
uniform int u_has_emit;
uniform vec3 u_light;        // 昼の光の強さと色（夜は暗く、夕方は赤み）
uniform float u_night;       // 夜の明かりの強さ
out vec4 frag;
const float PI = 3.14159265358979;
void main() {
    vec3 ray = normalize(u_fwd + v_ndc.x * u_tx * u_right + v_ndc.y * u_ty * u_up);
    float s = clamp(dot(ray, u_zen), -1.0, 1.0);
    float az = atan(dot(ray, u_east), dot(ray, u_north));          // 北 = 0、東 = +π/2
    float u1 = az / (2.0 * PI);
    float u0 = fract(u1);
    float v = acos(s) / PI;                                         // 0 = 天頂
    vec2 dx0 = vec2(dFdx(u0), dFdx(v)), dy0 = vec2(dFdy(u0), dFdy(v));
    vec2 dx1 = vec2(dFdx(u1), dFdx(v)), dy1 = vec2(dFdy(u1), dFdy(v));
    bool use1 = abs(dx1.x) + abs(dy1.x) < abs(dx0.x) + abs(dy0.x);
    vec2 gx = use1 ? dx1 : dx0, gy = use1 ? dy1 : dy0;
    vec4 c = textureGrad(u_tex, vec2(u0, v), gx, gy);
    if (c.a < 0.02) discard;
    vec3 col = c.rgb * u_light;
    if (u_has_emit == 1) col += textureGrad(u_emit, vec2(u0, v), gx, gy).rgb * u_night;
    frag = vec4(col, c.a);
}
"""


# ---------------------------------------------------------------- 月・火星の地形
TERRAIN_VS = """#version 330 core
layout(location=0) in vec3 a_pos;       // 目からの位置 [km]（天体の座標軸）
layout(location=1) in vec3 a_nrm;
layout(location=2) in vec2 a_uv;
uniform mat4 u_rot;                     // 天体の座標軸 → 黄道座標（回転だけ）
uniform float u_km;                     // km → AU
uniform mat4 u_viewproj;
""" + LOGDEPTH_VS + """
out vec3 v_n;
out vec2 v_uv;
out float v_dist;
out vec3 v_local;
void main() {
    vec3 w = mat3(u_rot) * (a_pos * u_km);
    v_n = mat3(u_rot) * a_nrm;
    v_uv = a_uv;
    v_dist = length(a_pos);
    v_local = a_pos;
    gl_Position = u_viewproj * vec4(w, 1.0);
    v_logz = 1.0 + u_logc * gl_Position.w;
}
"""

TERRAIN_FS = """#version 330 core
in vec3 v_n;
in vec2 v_uv;
in float v_dist;
in vec3 v_local;
""" + LOGDEPTH_FS + """
uniform sampler2D u_tex;
uniform vec3 u_sundir;       // 太陽の方向
uniform vec3 u_zen;          // 天頂
uniform float u_sunvis;      // 太陽が見えている割合（日食など）
uniform int u_planet;        // 0 = 月, 1 = 火星
uniform vec3 u_haze;         // 遠くがかすむ色（火星のちり）
uniform float u_earthshine;  // 地球の明かり（月の夜）
out vec4 frag;

float hash(vec3 p) { return fract(sin(dot(p, vec3(12.9898, 78.233, 37.719))) * 43758.5453); }
float vnoise(vec3 p) {
    vec3 i = floor(p), f = fract(p);
    f = f * f * (3.0 - 2.0 * f);
    float n = mix(mix(mix(hash(i), hash(i + vec3(1,0,0)), f.x), mix(hash(i + vec3(0,1,0)), hash(i + vec3(1,1,0)), f.x), f.y),
                  mix(mix(hash(i + vec3(0,0,1)), hash(i + vec3(1,0,1)), f.x), mix(hash(i + vec3(0,1,1)), hash(i + vec3(1,1,1)), f.x), f.y), f.z);
    return n;
}
void main() {
    writeDepth();
    vec3 base = texture(u_tex, v_uv).rgb;
    // 近くは地図より細かい模様（砂・小石）を足す
    float near = 1.0 - smoothstep(0.05, 3.0, v_dist);
    float dn = vnoise(v_local * 180.0) * 0.5 + vnoise(v_local * 37.0) * 0.35 + vnoise(v_local * 7.0) * 0.15;
    base *= mix(1.0, 0.75 + 0.5 * dn, 0.35 + 0.65 * near);
    vec3 n = normalize(v_n);
    float ndl = max(dot(n, u_sundir), 0.0);
    // 太陽が地平線の下なら光は来ない（地形の影は大まかに）
    float sunUp = smoothstep(-0.01, 0.02, dot(u_sundir, u_zen));
    float light = ndl * sunUp * u_sunvis;
    vec3 col;
    if (u_planet == 1) {
        float sky = 0.18 * smoothstep(-0.15, 0.1, dot(u_sundir, u_zen));
        col = base * (light * vec3(1.0, 0.92, 0.82) * 1.1 + sky * vec3(0.9, 0.7, 0.55));
        float fog = 1.0 - exp(-v_dist / 90.0);
        col = mix(col, u_haze, fog * 0.75);
    } else {
        col = base * (light * 1.25 + u_earthshine * vec3(0.55, 0.65, 0.85));
    }
    frag = vec4(col, 1.0);
}
"""


# ---------------------------------------------------------------- ドーム（魚眼）表示
# 5つの向き（前・右・左・上・下）に描いた絵を、等距離射影の魚眼（中心からの距離＝天頂からの角度）に並べ直す。
DOME_FS = """#version 330 core
in vec2 v_uv;
uniform sampler2D u_front;
uniform sampler2D u_right;
uniform sampler2D u_left;
uniform sampler2D u_up;
uniform sampler2D u_down;
uniform float u_half;      // 円の縁までの角度 [rad]（180度のドームなら π/2）
out vec4 frag;
vec2 uvOf(vec3 d, vec3 F, vec3 R, vec3 U) {
    float z = dot(d, F);
    return vec2(dot(d, R) / z, dot(d, U) / z) * 0.5 + 0.5;
}
void main() {
    vec2 p = v_uv * 2.0 - 1.0;
    float r = length(p);
    if (r > 1.0) { frag = vec4(0.0, 0.0, 0.0, 1.0); return; }
    float th = r * u_half;
    float ph = atan(p.y, p.x);
    vec3 d = vec3(sin(th) * cos(ph), sin(th) * sin(ph), cos(th));   // x:右 y:上 z:前
    vec3 a = abs(d);
    vec3 c;
    if (d.z >= a.x && d.z >= a.y) {
        c = texture(u_front, uvOf(d, vec3(0, 0, 1), vec3(1, 0, 0), vec3(0, 1, 0))).rgb;
    } else if (a.x >= a.y) {
        if (d.x > 0.0) c = texture(u_right, uvOf(d, vec3(1, 0, 0), vec3(0, 0, -1), vec3(0, 1, 0))).rgb;
        else           c = texture(u_left,  uvOf(d, vec3(-1, 0, 0), vec3(0, 0, 1), vec3(0, 1, 0))).rgb;
    } else {
        if (d.y > 0.0) c = texture(u_up,   uvOf(d, vec3(0, 1, 0), vec3(1, 0, 0), vec3(0, 0, -1))).rgb;
        else           c = texture(u_down, uvOf(d, vec3(0, -1, 0), vec3(1, 0, 0), vec3(0, 0, 1))).rgb;
    }
    // 縁をほんの少しぼかす（ドームの縁のギザギザを目立たなくする）
    c *= smoothstep(1.0, 0.995, r);
    frag = vec4(c, 1.0);
}
"""


ECLIPSE_GLSL = """
// 月の影：この点から見て、太陽がどれだけ見えているか（1=全部、0=皆既）
uniform vec4 u_occ;          // 月（xyz: 目からの位置 [AU], w: 半径。w=0 なら無し）
uniform vec3 u_sunpos;       // 太陽（目からの位置 [AU]）
uniform float u_sun_r;
float eclFrac(float rs, float ro, float d) {
    if (d >= rs + ro) return 0.0;
    if (d <= abs(ro - rs)) return ro >= rs ? 1.0 : (ro * ro) / (rs * rs);
    float a = rs * rs * acos(clamp((d * d + rs * rs - ro * ro) / (2.0 * d * rs), -1.0, 1.0));
    float b = ro * ro * acos(clamp((d * d + ro * ro - rs * rs) / (2.0 * d * ro), -1.0, 1.0));
    float c = 0.5 * sqrt(max(0.0, (-d + rs + ro) * (d + rs - ro) * (d - rs + ro) * (d + rs + ro)));
    return clamp((a + b - c) / (3.14159265 * rs * rs), 0.0, 1.0);
}
float sunVis(vec3 p) {
    if (u_occ.w <= 0.0) return 1.0;
    vec3 ds = u_sunpos - p;
    vec3 dobj = u_occ.xyz - p;
    float ls = length(ds), lo = length(dobj);
    if (lo >= ls || lo <= u_occ.w) return 1.0;
    float rs = asin(min(1.0, u_sun_r / ls));
    float ro = asin(min(1.0, u_occ.w / lo));
    float d = atan(length(cross(ds, dobj)), dot(ds, dobj));
    return 1.0 - eclFrac(rs, ro, d);
}
"""

# ---------------------------------------------------------------- 地球の地形（日本：地理院タイル）
EARTH_TERRAIN_VS = """#version 330 core
layout(location=0) in vec3 a_pos;       // 網目を作ったときの目からの位置 [km]（地球に固定した座標）
layout(location=1) in vec3 a_nrm;
layout(location=2) in vec2 a_near;      // 近景の写真の位置
layout(location=3) in vec2 a_far;       // 遠景の写真の位置
layout(location=4) in vec2 a_coarse;    // 粗い写真の位置
layout(location=5) in vec2 a_globe;     // 地球全体の地図の位置
uniform mat4 u_rot;                     // 地球に固定した座標 → 黄道座標
uniform float u_km;                     // km → AU
uniform vec3 u_shift;                   // 網目を作ってから目が動いた分 [km]（地球に固定した座標）
uniform mat4 u_viewproj;
""" + LOGDEPTH_VS + """
out vec3 v_n;
out vec2 v_near;
out vec2 v_far;
out vec2 v_coarse;
out vec2 v_globe;
out float v_dist;
out vec3 v_world;
out vec3 v_rel;                         // 目からの位置 [km]（地球に固定した座標）
out float v_alt;                        // 海面からの高さ [km]
uniform vec3 u_upE;                     // 目の真上の向き（地球に固定した座標）
uniform float u_eyealt;                 // 目の高さ（海面から）[km]
void main() {
    vec3 p = a_pos - u_shift;
    v_rel = p;
    float up = dot(p, u_upE);
    v_alt = u_eyealt + up + (dot(p, p) - up * up) / (2.0 * 6371.0);   // 地球が丸いので、遠くは下がる
    v_coarse = a_coarse;
    vec3 w = mat3(u_rot) * (p * u_km);
    v_world = w;
    v_n = mat3(u_rot) * a_nrm;
    v_near = a_near;
    v_far = a_far;
    v_globe = a_globe;
    v_dist = length(p);
    gl_Position = u_viewproj * vec4(w, 1.0);
    v_logz = 1.0 + u_logc * gl_Position.w;
}
"""

EARTH_TERRAIN_FS = """#version 330 core
in vec3 v_n;
in vec2 v_near;
in vec2 v_far;
in vec2 v_coarse;
in vec2 v_globe;
in float v_dist;
in vec3 v_world;
in vec3 v_rel;
in float v_alt;
""" + LOGDEPTH_FS + ECLIPSE_GLSL + """
uniform vec3 u_upE;
uniform vec3 u_eastE;
uniform vec3 u_northE;
uniform float u_eyealt;
uniform float u_unkai;          // 雲海のてっぺんの高さ [km]（0 なら出さない）
uniform vec3 u_sunloc;          // 太陽の向き（東・北・上）
uniform vec3 u_moonloc;         // 月の向き（東・北・上）
uniform float u_moonlight;      // 月明かりの強さ（満月で 1）
uniform float u_time;           // 時間 [時]（雲がゆっくり流れる・波がゆれる）
uniform float u_glitter;        // 海の光の道（1：出す）
uniform float u_rt;             // 実際の時間 [秒]（波のきらめき）
uniform float u_citynight;      // 街の夜景の強さ（夜ほど 1）
uniform float u_sparkle;        // 街の灯りを1つずつの光の粒で描く（軽いモードでは 0：ぼんやりした明るさだけ）
uniform sampler2D u_near;
uniform sampler2D u_far;
uniform sampler2D u_coarse;
uniform sampler2D u_detail;     // 低いところから見るときの、細かい写真
uniform vec4 u_dmap;            // 近景の写真の位置 → 細かい写真の位置（倍率 xy, ずらし zw）。使わないときは倍率 0
uniform sampler2D u_globe;      // 地球全体の昼の地図
uniform sampler2D u_lights;     // 夜の街明かり
uniform vec3 u_sundir;
uniform vec3 u_zen;
uniform float u_sunvis;
uniform vec3 u_haze;            // 遠くがかすむ色（空の色）
uniform float u_hazekm;         // かすみの距離 [km]（高いところほど長い）
uniform float u_lightsOn;       // 街明かりの強さ（夜ほど強い）
out vec4 frag;
bool inside(vec2 t) { return t.x > 0.0 && t.y > 0.0 && t.x < 1.0 && t.y < 1.0; }
float hash2(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
// 大きな座標でもくずれない乱数（ます目の番号を整数のまま混ぜる。sin を使うと遠い座標で縞模様になる）
float hashc(vec2 c, int k) {
    uvec2 v = uvec2(ivec2(c) + ivec2(k * 7919, k * 104729));
    v = v * 1664525u + 1013904223u;
    v.x += v.y * 1664525u; v.y += v.x * 1664525u;
    v ^= v >> 16u;
    v.x += v.y * 1664525u; v.y += v.x * 1664525u;
    v ^= v >> 16u;
    return float((v.x ^ v.y) & 0xffffffu) / 16777216.0;
}
float vnoise(vec2 p) {
    vec2 i = floor(p), f = fract(p);
    vec2 u = f * f * (3.0 - 2.0 * f);
    return mix(mix(hash2(i), hash2(i + vec2(1, 0)), u.x), mix(hash2(i + vec2(0, 1)), hash2(i + vec2(1, 1)), u.x), u.y);
}
float fbm5(vec2 p) {
    float v = 0.0, a = 0.5;
    for (int i = 0; i < 5; i++) { v += a * vnoise(p); p = p * 2.07 + vec2(3.1, 1.7); a *= 0.5; }
    return v;
}
// 雲海：山の上から見下ろす、雲のてっぺんの海。地面がてっぺんより低いところは雲にかくれる（高い山だけ頭を出す）
vec4 unkai(vec3 d, float below) {
    float dz = dot(d, u_upE);
    // 目から、高さ u_unkai の（丸い）面までの距離：eyealt + dz s + (1 - dz²) s² / 2R = top
    float a = (1.0 - dz * dz) / (2.0 * 6371.0);
    float b = dz, c = u_eyealt - u_unkai;
    float disc = b * b - 4.0 * a * c;
    float s = (a > 1e-9 && disc > 0.0) ? (-b - sqrt(disc)) / (2.0 * a) : -c / min(b, -1e-4);
    vec3 q = d * s;
    vec2 uv = vec2(dot(q, u_eastE), dot(q, u_northE)) + vec2(u_time * 0.9, u_time * 0.25);   // ゆっくり流れる
    // もこもこ：大きなうねり＋細かい凹凸。凹凸の傾きから、光の当たり方を作る
    float e = 0.06;
    float h0 = fbm5(uv / 1.6);
    float hx = fbm5((uv + vec2(e, 0.0)) / 1.6);
    float hy = fbm5((uv + vec2(0.0, e)) / 1.6);
    vec3 n = normalize(vec3(-(hx - h0) / e * 0.55, -(hy - h0) / e * 0.55, 1.0));
    float sunUp = u_sunloc.z;
    float day = smoothstep(-0.10, 0.06, sunUp);
    float low = 1.0 - smoothstep(0.02, 0.35, sunUp);             // 朝日・夕日のころ
    vec3 sunc = mix(vec3(1.0, 0.98, 0.95), vec3(1.0, 0.55, 0.38), low);
    float lam = clamp(dot(n, normalize(u_sunloc + vec3(0.0, 0.0, 0.05))), 0.0, 1.0);
    vec3 shade = mix(vec3(0.42, 0.48, 0.62), vec3(0.62, 0.45, 0.55), low);   // 影の側は青っぽく（朝は紫がかる）
    vec3 col = mix(shade, sunc, mix(0.35, 0.95, lam)) * (0.25 + 0.75 * day);
    // 日の出前のうす明かり：雲の海がピンクに染まる
    col += vec3(0.55, 0.30, 0.35) * smoothstep(-0.16, -0.02, sunUp) * (1.0 - smoothstep(-0.02, 0.06, sunUp)) * 0.45;
    // 夜：月明かりだけ
    col = mix(vec3(0.010, 0.014, 0.022) + vec3(0.10, 0.12, 0.16) * u_moonlight * (0.6 + 0.4 * lam), col, smoothstep(-0.16, -0.04, sunUp));
    col *= 0.9 + 0.2 * h0;
    // 山すそでは、雲がうすく切れる（山が雲から頭を出すところ）
    float thick = smoothstep(0.0, 0.05 + 0.18 * fbm5(uv * 1.7 + 4.0), below);
    float alpha = thick * (u_unkai < 0.45 ? 0.82 : 1.0);           // 低い朝もやは、少しすける
    return vec4(col, alpha);
}
// 海の光の道：波の面がいろいろな向きを向いているので、月や太陽の真下に、たてにのびた光の帯ができる
vec3 glitter(vec3 d, vec3 L, float strength) {
    if (L.z <= -0.02) return vec3(0.0);
    vec3 v = -vec3(dot(d, u_eastE), dot(d, u_northE), dot(d, u_upE));     // 水面から目への向き（東・北・上）
    vec3 hv = normalize(v + L);
    float tan2 = (1.0 - hv.z * hv.z) / max(hv.z * hv.z, 1e-4);
    const float s2 = 0.012;                                      // 波の傾きのばらつき（おだやかな海）
    float p = exp(-tan2 / s2) / (3.14159 * s2 * pow(max(hv.z, 0.05), 4.0));
    float fres = 0.02 + 0.98 * pow(1.0 - max(dot(v, hv), 0.0), 5.0);
    return vec3(p * fres * strength / max(4.0 * v.z, 0.02));
}
// パッチの端に近づくほど 0（細かい写真から粗い写真へ、境目が見えないようになめらかにつなぐ）
float edgew(vec2 t) {
    float e = min(min(t.x, t.y), min(1.0 - t.x, 1.0 - t.y));
    return inside(t) ? smoothstep(0.0, 0.12, e) : 0.0;
}
vec3 layer(vec3 under, sampler2D tex, vec2 t) {
    if (!inside(t)) return under;
    vec4 c = texture(tex, t);
    return mix(under, c.rgb, edgew(t) * step(0.5, c.a));
}
void main() {
    writeDepth();
    vec3 base = texture(u_globe, v_globe).rgb;           // 粗いものから順に重ねる
    base = layer(base, u_coarse, v_coarse);
    base = layer(base, u_far, v_far);
    base = layer(base, u_near, v_near);
    if (u_dmap.x > 0.0) base = layer(base, u_detail, v_near * u_dmap.xy + u_dmap.zw);
    vec3 photo = base;
    // 航空写真は街なか（屋上・道路）がとても白っぽく写っているので、少しだけ濃く・暗くする
    //（そのままだと、日なたの斜面の明るさが足されて雪のように白くとんでしまう）
    float lum = dot(base, vec3(0.3, 0.55, 0.15));
    base = mix(base, pow(base, vec3(1.6)) * vec3(1.0, 0.97, 0.9), smoothstep(0.3, 0.7, lum));   // 森や海（暗いところ）はそのまま
    // 写真は昼の明るさで写っているので、太陽の高さと斜面の向きで明るさを変える
    vec3 n = normalize(v_n);
    float sunUp = smoothstep(-0.12, 0.10, dot(u_sundir, u_zen));
    float ndl = max(dot(n, u_sundir), 0.0);
    float flatl = max(dot(u_zen, u_sundir), 0.05);
    float slope = clamp(ndl / flatl, 0.35, 1.15);          // 平らなところを 1 とした、斜面の明るさ
    float day = sunUp * pow(sunVis(v_world), 0.4);        // 月の影の中は暗い（空から見ると、影が地面を走る）。目の慣れに合わせて少しやわらげる
    vec3 col = base * (0.015 + day * mix(1.0, slope, 0.55));
    // 夕方は赤っぽく
    float low = 1.0 - smoothstep(0.0, 0.25, dot(u_sundir, u_zen));
    col *= mix(vec3(1.0), vec3(1.15, 0.85, 0.65), low * sunUp);
    // 夜の街明かり
    vec3 lights = texture(u_lights, v_globe).rgb;
    col += lights * u_lightsOn * vec3(1.0, 0.85, 0.6) * 0.9;
    vec3 d = normalize(v_rel);
    // 街の夜景：航空写真で家や道路の多いところ（灰色っぽいところ）に、街灯や窓の灯りを光の粒としてちりばめる。
    // 街明かりの地図（宇宙から見た夜の地球）で、大きな街ほど明るく・多く
    if (u_citynight > 0.0) {
        float mx = max(photo.r, max(photo.g, photo.b));
        float mn = min(photo.r, min(photo.g, photo.b));
        float sat = (mx - mn) / max(mx, 1e-3);
        float plum = dot(photo, vec3(0.3, 0.55, 0.15));
        float urban = (1.0 - smoothstep(0.07, 0.20, sat)) * smoothstep(0.12, 0.24, plum) * (1.0 - smoothstep(0.80, 0.97, plum));
        urban *= 1.0 - smoothstep(0.0, 0.05, photo.g - max(photo.r, photo.b));   // 森や田畑（緑）は街ではない
        if (v_alt < 0.004 && dot(n, u_zen) > 0.995) urban = 0.0;          // 海の上には灯りはない
        float region = clamp(dot(texture(u_lights, v_globe).rgb, vec3(0.333)) * 2.2, 0.0, 1.0);
        float k = urban * mix(0.30, 1.0, region);                      // 灯りがある割合
        // 地球に固定した 約40m のます目に、灯りを1つずつ置く（場所が変わらないよう経度・緯度で）
        vec2 g = vec2(v_globe.x * 360.0 * 2800.0 * cos(radians(90.0 - v_globe.y * 180.0)), v_globe.y * 180.0 * 2800.0);
        // 画面の上で丸い1〜2画素の点にする（斜めから見ると、ます目は細長くつぶれるので、画素の向きに直して測る）
        mat2 J = mat2(dFdx(g), dFdy(g));
        float det = abs(determinant(J));
        float areaPx = 1.0 / max(det, 1e-9);                         // ます目1つが何画素ぶんか
        vec2 c = floor(g);
        float r = hashc(c, 0);
        vec2 jp = c + 0.2 + 0.6 * vec2(hashc(c, 1), hashc(c, 2));
        vec2 pp = (det > 1e-9) ? inverse(J) * (g - jp) : vec2(1e3);  // 灯りまでの距離 [画素]
        float pt = (r < k) ? exp(-dot(pp, pp) / 0.9) * (0.6 + 1.4 * hashc(c, 3)) : 0.0;
        float w = (u_sparkle > 0.5) ? 1.0 - smoothstep(0.8, 4.0, areaPx) : 1.0;
        float v = mix(pt * 1.6, k * 0.45, w);
        float hue = hashc(c, 4);
        vec3 lc = hue < 0.55 ? vec3(1.0, 0.62, 0.26) : (hue < 0.9 ? vec3(1.0, 0.92, 0.80) : vec3(0.80, 0.90, 1.0));
        lc = mix(lc, vec3(1.0, 0.75, 0.45), w);
        col += lc * v * u_citynight * 0.9;
    }
    // 海：海面の高さで平らなところ。月や太陽が映る光の道
    if (u_glitter > 0.5 && v_alt < 0.004 && dot(n, u_zen) > 0.995) {
        // 細かい波のきらめき（光の道の中で、ちかちか光る）
        vec2 w = vec2(dot(v_rel, u_eastE), dot(v_rel, u_northE)) * 18.0;
        float spark = 0.55 + 0.9 * smoothstep(0.55, 1.0, vnoise(w + vec2(u_rt * 1.3, u_rt * 0.8)) * vnoise(w * 2.3 - u_rt * 1.1) * 1.8);
        float sunk = smoothstep(-0.02, 0.04, u_sunloc.z) * pow(sunVis(v_world), 0.4);
        vec3 sunc = mix(vec3(1.0, 0.62, 0.35), vec3(1.0, 0.95, 0.85), smoothstep(0.05, 0.4, u_sunloc.z));
        col += min(glitter(d, u_sunloc, 0.12 * sunk), vec3(1.6)) * sunc * spark;
        col += glitter(d, u_moonloc, 0.18 * u_moonlight) * vec3(0.9, 0.93, 1.0) * spark;
        col = min(col, vec3(4.0));
    }
    float dist = v_dist;
    if (u_unkai > 0.0 && u_eyealt > u_unkai && v_alt < u_unkai) {
        vec4 c = unkai(d, u_unkai - v_alt);
        col = mix(col, c.rgb, c.a);
    }
    // 遠くは空の色にかすむ
    float fog = 1.0 - exp(-dist / u_hazekm);
    col = mix(col, u_haze, clamp(fog, 0.0, 0.92));
    frag = vec4(col, 1.0);
}
"""


# ---------------------------------------------------------------- 3D都市モデル（PLATEAUの建物）
BUILDING_VS = """#version 330 core
layout(location=0) in vec3 a_pos;       // メッシュの中心からの位置 [km]（地球に固定した座標）
layout(location=1) in vec2 a_wall;      // 壁の上の位置 [m]（横, 地面からの高さ）。屋根は -100
layout(location=2) in vec2 a_bld;       // 建物ごとの乱数, 建物の高さ [m]
uniform mat4 u_rot;
uniform float u_km;
uniform vec3 u_shift;                   // 目の位置 − メッシュの中心 [km]
uniform mat4 u_viewproj;
""" + LOGDEPTH_VS + """
out vec3 v_p;
out vec2 v_wall;
out vec2 v_bld;
out float v_dist;
out vec3 v_world;
void main() {
    vec3 p = a_pos - u_shift;
    vec3 w = mat3(u_rot) * (p * u_km);
    v_world = w;
    v_p = p;
    v_wall = a_wall;
    v_bld = a_bld;
    v_dist = length(p);
    gl_Position = u_viewproj * vec4(w, 1.0);
    v_logz = 1.0 + u_logc * gl_Position.w;
}
"""

BUILDING_FS = """#version 330 core
in vec3 v_p;
in vec2 v_wall;
in vec2 v_bld;
in float v_dist;
in vec3 v_world;
""" + LOGDEPTH_FS + ECLIPSE_GLSL + """
uniform vec3 u_sundir;
uniform vec3 u_zen;
uniform vec3 u_haze;
uniform float u_hazekm;
uniform float u_lightsOn;
uniform mat4 u_rot;
out vec4 frag;
float hash(vec3 p) { return fract(sin(dot(p, vec3(12.9898, 78.233, 37.719))) * 43758.5453); }
void main() {
    writeDepth();
    vec3 nl = normalize(cross(dFdx(v_p), dFdy(v_p)));      // 面の向き（平らな面なので、画面の上の変化から求める）
    if (dot(nl, v_p) > 0.0) nl = -nl;                       // 目の側を向くように
    vec3 n = normalize(mat3(u_rot) * nl);
    bool roof = v_wall.y < -50.0;
    int ucls = int(floor(v_bld.x));                 // 用途のなかま（PLATEAU の bldg:usage）
    float seed = fract(v_bld.x);
    // 用途ごとの色（実際の街の色あいに近い、やわらかい色）
    vec3 c0 = vec3(0.66, 0.66, 0.66), c1 = vec3(0.66, 0.66, 0.66);
    if (ucls == 1) { c0 = vec3(0.55, 0.62, 0.70); c1 = vec3(0.70, 0.74, 0.78); }        // 業務（オフィス）：青みのガラス
    else if (ucls == 2) { c0 = vec3(0.80, 0.72, 0.60); c1 = vec3(0.90, 0.84, 0.74); }   // 商業：あたたかいベージュ
    else if (ucls == 3) { c0 = vec3(0.82, 0.76, 0.66); c1 = vec3(0.92, 0.88, 0.80); }   // 宿泊（ホテル）
    else if (ucls == 4) { c0 = vec3(0.82, 0.78, 0.70); c1 = vec3(0.93, 0.90, 0.84); }   // 住宅：白〜クリーム
    else if (ucls == 5) { c0 = vec3(0.74, 0.72, 0.68); c1 = vec3(0.88, 0.86, 0.82); }   // 共同住宅（マンション）
    else if (ucls == 6) { c0 = vec3(0.72, 0.58, 0.48); c1 = vec3(0.82, 0.70, 0.58); }   // 官公庁・学校・病院：れんが色
    else if (ucls == 7) { c0 = vec3(0.60, 0.64, 0.60); c1 = vec3(0.70, 0.74, 0.70); }   // 運輸・倉庫
    else if (ucls == 8) { c0 = vec3(0.58, 0.63, 0.68); c1 = vec3(0.68, 0.72, 0.76); }   // 工場
    else { c0 = vec3(0.62, 0.63, 0.65); c1 = vec3(0.80, 0.76, 0.68); }                 // そのほか・不明
    bool castle = ucls == 9;
    if (castle) { c0 = vec3(0.90, 0.89, 0.86); c1 = vec3(0.95, 0.94, 0.91); }        // 天守閣：白い壁
    vec3 alb = mix(c0, c1, seed);
    alb *= 0.88 + 0.24 * fract(seed * 7.13);
    // 天守閣の土台（石垣）：高さの下から4分の1ほど。灰色の石を、少しずつ色を変えて積む
    bool stone = castle && !roof && v_wall.y < 0.25 * v_bld.y;
    if (stone) {
        float row = floor(v_wall.y / 0.9);
        float col_ = floor(v_wall.x / 1.6 + 0.5 * mod(row, 2.0));
        float k = hash(vec3(row, col_, seed * 31.0));
        alb = vec3(0.50, 0.49, 0.46) * (0.80 + 0.35 * k);
        vec2 f = vec2(fract(v_wall.x / 1.6 + 0.5 * mod(row, 2.0)), fract(v_wall.y / 0.9));
        float joint = 1.0 - step(0.06, f.x) * step(f.x, 0.94) * step(0.08, f.y) * step(f.y, 0.92);
        alb *= 1.0 - 0.30 * joint * (1.0 - smoothstep(0.6, 2.0, v_dist));   // 近くでは石のすきまが見える
    }
    if (roof && v_wall.x < -150.0) {
        // LOD2 の屋根：傾いた屋根は瓦・銅板・スレートなど、平らな屋上はコンクリート
        float up = abs(dot(n, u_zen));
        float r = fract(seed * 13.37);
        vec3 tile;
        if (castle) tile = vec3(0.42, 0.60, 0.53);                        // 緑青の銅板
        else if (r < 0.45) tile = vec3(0.30, 0.31, 0.34);                // いぶし瓦
        else if (r < 0.65) tile = vec3(0.36, 0.44, 0.54);                // 青みのスレート・金属
        else if (r < 0.85) tile = vec3(0.56, 0.35, 0.27);                // 赤茶の瓦
        else tile = vec3(0.40, 0.55, 0.47);                              // 緑の屋根
        vec3 flat_ = vec3(0.60, 0.60, 0.58) * (0.80 + 0.30 * fract(seed * 5.71));
        alb = mix(tile, flat_, castle ? 0.0 : smoothstep(0.95, 0.99, up));
    } else if (roof) alb *= 0.72;
    float sunUp = smoothstep(-0.12, 0.10, dot(u_sundir, u_zen));
    float day = sunUp * pow(sunVis(v_world), 0.4);
    float ndl = max(dot(n, u_sundir), 0.0);
    float sky = 0.30 + 0.15 * dot(n, u_zen);
    vec3 col = alb * (0.015 + day * (sky + 0.95 * ndl));
    float low = 1.0 - smoothstep(0.0, 0.25, dot(u_sundir, u_zen));
    col *= mix(vec3(1.0), vec3(1.15, 0.85, 0.65), low * sunUp);
    if (!roof && !castle && v_wall.y > 1.5 && v_wall.y < v_bld.y - 1.0) {
        // 窓：階の高さ 3.5m、幅 3m ごと。遠くでは細かい模様が見えないので、ならす
        float fl = floor(v_wall.y / 3.5);
        float cw = floor(v_wall.x / 3.0);
        vec2 f = vec2(fract(v_wall.x / 3.0), fract(v_wall.y / 3.5));
        float win = step(0.22, f.x) * step(f.x, 0.78) * step(0.30, f.y) * step(f.y, 0.82);
        float far = smoothstep(1.2, 4.0, v_dist);
        win = mix(win, 0.25, far);
        vec3 glass = col * 0.55 + vec3(0.03, 0.05, 0.08) * day;
        col = mix(col, glass, win * (ucls == 1 ? 0.9 : 0.7));     // オフィスは窓（ガラス）が多い
        float lit = step(hash(vec3(fl, cw, seed * 97.0)), 0.42);
        lit = mix(lit, 0.42, far);
        col += win * lit * u_lightsOn * vec3(1.0, 0.82, 0.52) * 1.1;
    }
    if (castle && !roof) col += u_lightsOn * (stone ? vec3(0.10, 0.10, 0.09) : vec3(0.30, 0.28, 0.24));    // 夜はライトアップ（石垣は少しだけ）
    col += alb * u_lightsOn * vec3(0.045, 0.04, 0.035);     // 夜は街の明かりで、建物の形がうっすら見える
    float fog = 1.0 - exp(-v_dist / u_hazekm);
    col = mix(col, u_haze, clamp(fog, 0.0, 0.92));
    frag = vec4(col, 1.0);
}
"""


# ---------------------------------------------------------------- 立体視（赤青メガネ）
# 左の目の絵を赤に、右の目の絵を青緑に。色が少し残るように、赤は緑・青もまぜる（オプティマイズド・アナグリフ）。
ANAGLYPH_FS = """#version 330 core
in vec2 v_uv;
uniform sampler2D u_left;
uniform sampler2D u_right;
out vec4 frag;
void main() {
    vec3 l = texture(u_left, v_uv).rgb;
    vec3 r = texture(u_right, v_uv).rgb;
    frag = vec4(0.7 * l.g + 0.3 * l.b, r.g, r.b, 1.0);
}
"""


# ---------------------------------------------------------------- 雲とオーロラ（地上から見る空）
_SKYRAY = """#version 330 core
in vec2 v_ndc;
uniform vec3 u_fwd;
uniform vec3 u_right;
uniform vec3 u_up;
uniform float u_tx;
uniform float u_ty;
uniform vec3 u_zen;
uniform vec3 u_north;
uniform vec3 u_east;
uniform float u_eyekm;          // 目の高さ（海面から）[km]
uniform vec2 u_origin;          // 目の位置（東・北 [km]、雲やオーロラを地面に固定するため）
uniform float u_lat;            // 目の緯度 [度]
uniform float u_time;           // 時間 [時]（雲が流れる・オーロラがゆらぐ）
out vec4 frag;
const float R = 6371.0;
float hash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
float noise(vec2 p) {
    vec2 i = floor(p), f = fract(p);
    vec2 u = f * f * (3.0 - 2.0 * f);
    return mix(mix(hash(i), hash(i + vec2(1, 0)), u.x), mix(hash(i + vec2(0, 1)), hash(i + vec2(1, 1)), u.x), u.y);
}
float fbm(vec2 p) {
    float v = 0.0, a = 0.5;
    for (int i = 0; i < 6; i++) { v += a * noise(p); p = p * 2.03 + vec2(1.7, 9.2); a *= 0.5; }
    return v;
}
// 目から、高さ hk の球面までの距離（当たらなければ -1）
float shell(vec3 d, float hk, bool far_side) {
    float r0 = R + u_eyekm;
    float b = r0 * d.z;                    // d は (東, 北, 上)
    float c = r0 * r0 - (R + hk) * (R + hk);
    float disc = b * b - c;
    if (disc < 0.0) return -1.0;
    float s = sqrt(disc);
    float t1 = -b - s, t2 = -b + s;
    if (far_side) return t2 > 0.0 ? t2 : -1.0;
    if (t1 > 0.0) return t1;
    return t2 > 0.0 ? t2 : -1.0;
}
vec3 local_ray() {
    vec3 ray = normalize(u_fwd + v_ndc.x * u_tx * u_right + v_ndc.y * u_ty * u_up);
    return vec3(dot(ray, u_east), dot(ray, u_north), dot(ray, u_zen));
}
"""

CLOUD_FS = _SKYRAY + ECLIPSE_GLSL + """
uniform float u_km;
uniform float u_cover;          // 雲の量（0〜1）
uniform float u_cloudkm;        // 雲の高さ [km]
uniform vec3 u_sunloc;          // 太陽の向き（東・北・上）
uniform float u_sunvis;
uniform float u_moon;           // 月明かり（0〜1）
uniform float u_city;           // 街明かり（雲の下が照らされる）
void main() {
    vec3 d = local_ray();
    bool above = u_eyekm > u_cloudkm;
    float t = shell(d, u_cloudkm, false);
    if (t < 0.0 || (!above && d.z < -0.02)) discard;
    vec2 p = u_origin + d.xy * t;
    vec2 q = p / 9.0 + vec2(u_time * 2.2, u_time * 0.7);          // 西風で流れる
    float n = fbm(q) * 0.75 + fbm(q * 3.1 + 7.0) * 0.25;
    float c = u_cover;
    float dens = smoothstep(1.0 - c * 0.95 - 0.05, 1.0 - c * 0.95 + 0.30, n);
    if (c > 0.95) dens = max(dens, 0.92);
    // 遠くの雲は地平線にかすむ
    float fade = 1.0 - smoothstep(120.0, 400.0, t);
    float a = dens * fade;
    if (a < 0.003) discard;
    // 明るさ：昼は白、夕方は赤やオレンジ、夜は月明かりと街明かり
    float sh = u_sunloc.z;
    vec3 pw = (u_east * d.x + u_north * d.y + u_zen * d.z) * t * u_km;
    // 雲のある場所から見た太陽の高さ：太陽の方へ遠い雲ほど、太陽が高く見える。雲は高いので、地上で沈んだあとも照らされる
    vec2 sunaz = normalize(u_sunloc.xy + vec2(1e-6));
    float ec = asin(clamp(sh, -1.0, 1.0)) + dot(d.xy * t, sunaz) / R;
    float dip = sqrt(2.0 * u_cloudkm / R);
    float sunlit = smoothstep(-dip - 0.006, -dip + 0.004, ec) * pow(sunVis(pw), 0.4);
    // 太陽の光が、雲まで来るあいだに通る空気の厚さ。低いほど青が散って、黄色 → オレンジ → 赤 → 深い赤に
    float eff = max(ec + dip, 0.0);
    float se = sin(eff);
    float Xs = 1.0 / (se + 0.025 * exp(-11.0 * se));
    vec3 ext = exp(-Xs * vec3(0.10, 0.22, 0.46) * 0.62);
    float bright = max(max(ext.r, ext.g), ext.b);
    vec3 sunc = ext / max(bright, 1e-3) * mix(0.55, 1.0, smoothstep(0.0, 0.6, bright));
    sunc = mix(sunc, vec3(1.0, 0.52, 0.48) * length(sunc) * 0.62, 0.28 * (1.0 - smoothstep(0.3, 0.8, bright)));   // 赤だけでなく、ピンクや紫がかった色も
    float thick = mix(1.0, 0.55, dens * c);                        // 厚いところは下が暗い
    // 太陽が雲より低くなると、雲は下から照らされる（夕焼け・朝焼けで、雲の底が燃えるように光る）
    float under = (above ? 0.0 : 1.0) * (1.0 - smoothstep(-0.01, 0.10, ec));
    vec3 lit = sunc * sunlit * mix(0.55 + 0.45 * thick, 1.25, under);
    // 影に入った雲や、日が沈んだあとの雲は、空の光で青灰色に
    float skyl = smoothstep(-0.20, 0.05, sh);
    lit += vec3(0.20, 0.24, 0.34) * skyl * (1.0 - sunlit) * 0.45 + vec3(0.25, 0.28, 0.35) * smoothstep(0.0, 0.4, sh) * 0.25;
    vec3 night = vec3(0.03, 0.035, 0.045) * u_moon + vec3(0.09, 0.06, 0.035) * u_city * (above ? 0.4 : 1.0);
    vec3 col = lit + night + vec3(0.004);
    if (above) col *= 1.08;                                        // 上から見ると、雲のてっぺんは明るい
    frag = vec4(col, a * 0.97);
}
"""

AURORA_FS = _SKYRAY + """
uniform float u_power;          // オーロラの強さ（0：なし、1：ふつう、2：磁気嵐）
uniform float u_dark;           // 空の暗さ（0〜1）
uniform vec2 u_mpole;           // 地磁気の北極（緯度, 経度 [度]）
uniform float u_lon;            // 目の経度 [度]
float mlat_of(vec2 en) {
    float lat = u_lat + en.y / 111.0;
    float lon = u_lon + en.x / (111.0 * max(cos(radians(u_lat)), 0.05));
    vec3 a = vec3(cos(radians(lat)) * cos(radians(lon)), cos(radians(lat)) * sin(radians(lon)), sin(radians(lat)));
    vec3 m = vec3(cos(radians(u_mpole.x)) * cos(radians(u_mpole.y)), cos(radians(u_mpole.x)) * sin(radians(u_mpole.y)), sin(radians(u_mpole.x)));
    return degrees(asin(clamp(dot(a, m), -1.0, 1.0)));
}
void main() {
    if (u_power <= 0.0 || u_dark <= 0.0) discard;
    vec3 d = local_ray();
    // 地平線より下（地面の向こう）には見えない
    if (u_eyekm < 95.0 && d.z < -sqrt(2.0 * max(u_eyekm, 0.0) / R)) discard;
    float t0 = shell(d, 95.0, false);
    float t1 = shell(d, 330.0, false);
    if (t0 < 0.0 && t1 < 0.0) discard;
    if (u_eyekm < 95.0) t0 = max(t0, 0.0); else t0 = 0.0;
    if (t1 < 0.0) t1 = t0 + 600.0;
    float center = 67.0 - 9.0 * (u_power - 1.0);                   // 磁気嵐のときは、オーロラの輪が南へ広がる
    float width = 3.5 + 2.5 * (u_power - 1.0);
    vec3 col = vec3(0.0);
    const int N = 24;
    for (int i = 0; i < N; i++) {
        float s = mix(t0, t1, (float(i) + 0.5) / float(N));
        vec3 p = d * s;
        float hk = length(vec3(p.xy, R + u_eyekm + p.z)) - R;
        if (hk < 95.0 || hk > 330.0) continue;
        vec2 en = u_origin * 0.0 + p.xy;
        float ml = abs(mlat_of(en));
        float band = exp(-pow((ml - center) / width, 2.0));
        if (band < 0.01) continue;
        // ゆらめくカーテン（東西にのびた筋）
        float along = (u_origin.x + p.x) / 60.0;
        float across = (u_origin.y + p.y) / 9.0;
        float curtain = pow(fbm(vec2(along * 0.6 + u_time * 0.8, across * 0.25 + sin(along * 0.7 + u_time) * 0.6)), 2.2) * 2.4;
        float rays = 0.6 + 0.4 * noise(vec2(along * 6.0, u_time * 3.0));
        float green = exp(-pow((hk - 115.0) / 22.0, 2.0));
        float red = exp(-pow((hk - 230.0) / 60.0, 2.0)) * (0.35 + 0.4 * (u_power - 1.0));
        vec3 c = vec3(0.10, 1.0, 0.42) * green + vec3(0.95, 0.18, 0.28) * red + vec3(0.35, 0.2, 0.9) * exp(-pow((hk - 100.0) / 6.0, 2.0)) * 0.5;
        col += c * band * curtain * rays;
    }
    col *= (t1 - t0) / float(N) / 55.0 * u_dark * min(u_power, 1.6);
    frag = vec4(col, 1.0);
}
"""


# ---------------------------------------------------------------- 皆既日食（コロナ・ダイヤモンドリング・プロミネンス）
CORONA_FS = """#version 330 core
in vec2 v_ndc;
uniform vec3 u_fwd;
uniform vec3 u_right;
uniform vec3 u_up;
uniform float u_tx;
uniform float u_ty;
uniform vec3 u_sun;        // 太陽の向き
uniform vec3 u_moon;       // 月の向き
uniform vec3 u_zen;
uniform float u_rs;        // 太陽の見かけの半径 [rad]
uniform float u_rm;        // 月の見かけの半径 [rad]
uniform float u_total;     // コロナの見え方（皆既で 1）
uniform float u_ring;      // ダイヤモンドリング・ベイリービーズの明るさ（0〜1）
uniform float u_seed;
uniform float u_gf;        // グリーンフラッシュの明るさ（0〜1）
uniform vec3 u_gfdir;      // 太陽のいちばん上の縁の向き（大気の屈折込み）
uniform vec3 u_gfh;        // 水平の向き（緑の光は横に細長い）
out vec4 frag;
float hash(float x) { return fract(sin(x * 127.1 + u_seed) * 43758.5453); }
float vnoise(float x) {
    float i = floor(x), f = fract(x);
    return mix(hash(i), hash(i + 1.0), f * f * (3.0 - 2.0 * f));
}
float ang(vec3 a, vec3 b) { return atan(length(cross(a, b)), dot(a, b)); }
void main() {
    vec3 ray = normalize(u_fwd + v_ndc.x * u_tx * u_right + v_ndc.y * u_ty * u_up);
    // グリーンフラッシュ（地形より先に描くので、山や島のうしろでは自然に隠れる）
    vec3 gcol = vec3(0.0);
    float ga = 0.0;
    if (u_gf > 0.0) {
        vec3 dg = ray - u_gfdir;
        float gx = dot(dg, u_gfh) / u_rs, gy = dot(dg, u_zen) / u_rs;
        ga = clamp(u_gf * 1.3 * exp(-(gx * gx / 0.40 + gy * gy / 0.012)), 0.0, 0.95);
        gcol = vec3(0.25, 1.0, 0.45);
    }
    float th = ang(ray, u_sun);
    if (th > u_rs * 9.0 || (u_total <= 0.0 && u_ring <= 0.0)) {
        if (ga <= 0.002) discard;
        frag = vec4(gcol, ga);              // 日食でないときは、ふつうに重ねる（明るい空の上でも緑に見える）
        return;
    }
    // 太陽のまわりの向き（太陽の「赤道」はだいたい地平線と平行とみなす）
    vec3 e1 = normalize(cross(u_sun, u_zen));
    vec3 e2 = cross(e1, u_sun);
    float phi = atan(dot(ray, e2), dot(ray, e1));
    float tm = ang(ray, u_moon);
    // 月の縁は山や谷でぎざぎざ（ベイリービーズのもと）
    vec3 f1 = normalize(cross(u_moon, u_zen));
    vec3 f2 = cross(f1, u_moon);
    float pm = atan(dot(ray, f2), dot(ray, f1));
    float rmEdge = u_rm * (1.0 + 0.0022 * (vnoise(pm * 38.0) - 0.5) + 0.0012 * (vnoise(pm * 140.0) - 0.5));
    bool inMoon = tm < rmEdge;
    vec3 col = vec3(0.0);
    float x = th / u_rs;
    if (!inMoon && u_total > 0.0 && x > 0.98) {
        // コロナ：内側ほど明るく、赤道の方向へ長い流線（ストリーマー）、極には細い羽毛（プルーム）
        float eq = pow(abs(cos(phi)), 2.0);
        float streamer = 0.35 + 0.9 * pow(vnoise(phi * 2.6 + 3.0), 2.0) * eq + 0.5 * pow(vnoise(phi * 9.0), 6.0);
        float plume = (1.0 - eq) * 0.35 * pow(vnoise(phi * 30.0), 3.0);
        float reach = mix(2.2, 6.0, eq * vnoise(phi * 2.6 + 3.0));
        float I = pow(1.0 / x, 2.6) * (streamer + plume) * exp(-(x - 1.0) / reach);
        I += 3.0 * exp(-(x - 1.0) * 9.0);                       // 太陽のすぐそばの明るい内部コロナ
        col += vec3(1.0, 0.97, 0.93) * I * 1.9 * u_total;
        // プロミネンス：縁のすぐ外の赤い炎
        float pr = pow(vnoise(phi * 22.0 + 11.0), 8.0) * 4.0;
        float hgt = 1.0 + 0.04 * vnoise(phi * 22.0 + 11.0);
        col += vec3(1.0, 0.25, 0.42) * pr * smoothstep(hgt, 1.0, x) * step(1.0, x) * u_total;
    }
    // ダイヤモンドリング：月の縁から、太陽がわずかにのぞいているところがまぶしく光る
    if (u_ring > 0.0) {
        bool lit = th < u_rs && !inMoon;
        if (lit) col += vec3(1.0, 0.98, 0.94) * 30.0 * u_ring;
        vec3 dir = normalize(u_sun - u_moon * dot(u_sun, u_moon));
        vec3 spot = normalize(u_sun + (u_sun - u_moon) / max(length(u_sun - u_moon), 1e-9) * u_rs);
        float ds = ang(ray, spot) / u_rs;
        col += vec3(1.0, 0.97, 0.9) * u_ring * (3.5 * exp(-ds * 3.2) + 0.8 * exp(-ds * 0.7));
        // 光のすじ（十字）
        vec3 g1 = normalize(cross(spot, u_zen));
        vec3 g2 = cross(g1, spot);
        float sx = abs(dot(ray - spot, g1)) / u_rs, sy = abs(dot(ray - spot, g2)) / u_rs;
        col += vec3(1.0) * u_ring * 0.6 * (exp(-sx * 30.0) * exp(-sy * 0.5) + exp(-sy * 30.0) * exp(-sx * 0.5));
    }
    frag = vec4(col + gcol * ga, 1.0);
}
"""


# 星座絵：絵の(0,0)〜(1,1)を、星座の中心に接する平面に貼る（中心から見ると、正しい向きに星と重なる）
CONART_VS = """#version 330 core
layout(location=0) in vec2 a_uv;
uniform vec3 u_o;      // 絵の左上の点（カメラ原点・1000倍）
uniform vec3 u_u;      // 絵の横の向き・長さ
uniform vec3 u_v;      // 絵の縦の向き・長さ
uniform mat4 u_viewproj;
out vec2 v_uv;
void main() {
    v_uv = a_uv;
    gl_Position = u_viewproj * vec4(u_o + a_uv.x * u_u + a_uv.y * u_v, 1.0);
    gl_Position.z = gl_Position.w * 0.999999;        // いちばん奥（星空と同じところ）に
}
"""

CONART_FS = """#version 330 core
in vec2 v_uv;
uniform sampler2D u_tex;
uniform vec3 u_color;
out vec4 frag;
void main() {
    float l = texture(u_tex, v_uv).r;
    vec2 e = min(v_uv, 1.0 - v_uv);
    l *= smoothstep(0.0, 0.04, min(e.x, e.y));        // 絵のふちを、なめらかに消す
    frag = vec4(u_color * l, 1.0);
}
"""


# ---------------------------------------------------------------- ブラックホールの重力レンズ
# 描きおわった画面を、ブラックホールのまわりで曲げて写しなおす（点のレンズ：β = θ − θE²/θ）。
# θ：見ている向きとブラックホールの角度、β：本当の光が来る向き。θE（アインシュタイン半径）の近くでは、
# うしろの光が輪のように広がり、内側には反対側の像が映る。影（θ < θsh）は真っ黒で、ふちに光の輪。
LENS_FS = """#version 330 core
in vec2 v_uv;
uniform sampler2D u_tex;
uniform vec2 u_c;               // ブラックホールの向き（接平面での x, y。tan で）
uniform vec2 u_t;               // 画面のはしの tan（横, たて）
uniform float u_te;             // アインシュタイン半径 [rad]
uniform float u_sh;             // 影の半径 [rad]
uniform vec3 u_spin;            // 光の輪の明るい側（画面の向き x, y）と強さ
uniform vec3 u_right;           // 画面の向き → 宇宙の向き（星をその場所に固定するため）
uniform vec3 u_up;
uniform vec3 u_fwd;
uniform float u_px;             // 1画素の角度 [rad]
uniform float u_stars;          // 銀河の中心の、びっしり集まった星の明るさ（0〜1）
out vec4 frag;
vec3 dir_of(vec2 xy) { return normalize(vec3(xy, 1.0)); }
float h1(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
// 銀河の中心のまわりの、びっしり集まった星（宇宙に固定した向きで、決まった場所に星を置く）
vec3 starfield(vec3 w) {
    float lon = atan(w.y, w.x);
    float z = clamp(w.z, -1.0, 1.0);
    const float K = 900.0;                       // 1周を何ますに分けるか（1ます 約0.4°）
    vec2 g = vec2(lon / 6.2831853 * K, z * K / 3.1415927);
    vec2 c0 = floor(g);
    vec3 col = vec3(0.0);
    float rad = max(u_px * 1.1, 0.00002);
    for (int i = -1; i <= 1; i++) for (int j = -1; j <= 1; j++) {
        vec2 c = c0 + vec2(float(i), float(j));
        for (int k = 0; k < 2; k++) {
            float r = h1(c + float(k) * 17.13);
            if (r > 0.10) continue;
            vec2 sp = c + vec2(h1(c + 3.7 + float(k)), h1(c + 9.1 + float(k) * 2.0));
            float lo = sp.x / K * 6.2831853;
            float zz = clamp(sp.y / K * 3.1415927, -1.0, 1.0);
            float cz = sqrt(1.0 - zz * zz);
            vec3 sd = vec3(cz * cos(lo), cz * sin(lo), zz);
            float a = length(cross(sd, w));
            float m = pow(h1(c + 5.3 + float(k) * 3.0), 6.0);          // 明るい星は少なく
            float b = exp(-a * a / (rad * rad)) * (0.10 + 1.6 * m);
            float t = h1(c + 7.7 + float(k));
            vec3 tint = t < 0.6 ? vec3(1.0, 0.85, 0.6) : (t < 0.9 ? vec3(1.0, 0.95, 0.85) : vec3(0.75, 0.85, 1.0));
            col += tint * b;
        }
    }
    return col;
}
void main() {
    vec2 xy = (v_uv * 2.0 - 1.0) * u_t;
    vec3 d = dir_of(xy);
    vec3 c = dir_of(u_c);
    float th = acos(clamp(dot(d, c), -1.0, 1.0));
    vec3 col;
    if (th < u_sh) {
        col = vec3(0.0);
    } else {
        float beta = th - u_te * u_te / max(th, 1e-6);
        vec3 perp = d - c * dot(d, c);
        float pl = length(perp);
        perp = pl > 1e-9 ? perp / pl : vec3(1.0, 0.0, 0.0);
        vec3 s = c * cos(beta) + perp * sin(beta);
        if (s.z <= 0.01) {
            col = vec3(0.0);
        } else {
            vec2 uv = (s.xy / s.z / u_t) * 0.5 + 0.5;
            vec2 e = min(uv, 1.0 - uv);
            float inside = smoothstep(-0.02, 0.03, min(e.x, e.y));      // 画面の外から来る光は、ないので暗く
            col = texture(u_tex, clamp(uv, 0.001, 0.999)).rgb * mix(0.35, 1.0, inside);
        }
        if (u_stars > 0.0) {
            vec3 w = normalize(u_right * s.x + u_up * s.y + u_fwd * s.z);
            col += starfield(w) * u_stars;
        }
    }
    // 影のふちの光の輪（ガスが光っている。回っているので、こちらに向かってくる側が明るい）
    float ring = u_sh > 0.0 ? exp(-pow((th - u_sh * 1.08) / (u_sh * 0.10), 2.0)) : 0.0;
    vec2 sd = xy - u_c;
    float side = 0.5 + 0.5 * dot(normalize(sd + 1e-9), u_spin.xy);
    col += vec3(1.0, 0.55, 0.18) * ring * (0.35 + 1.2 * side * side) * u_spin.z;
    frag = vec4(col, 1.0);
}
"""


# ---------------------------------------------------------------- 土星の環の粒（環のすぐ近くで見る）
# 目のまわりの大きさ S の箱の中に粒を並べ、目が動いても粒が宇宙に止まって見えるように箱をくり返す。
# S のちがう何段か（50m〜500km）を重ねると、近づくほど細かい粒が見えてきて、環の中へ入っていくように見える。
RINGP_VS = """#version 330 core
layout(location=0) in vec3 a_off;     // 箱の中の位置（0〜1）
layout(location=1) in vec2 a_rnd;     // 大きさ・まばらさ（0〜1）
uniform vec3 u_cam;                   // 目の位置（環の座標 [km]：x,y は環の面、z は面からの高さ）
uniform float u_S;                    // 箱の大きさ [km]
uniform float u_thick;                // 粒が散らばる厚さ（面から片側）[km]
uniform vec2 u_radii;                 // 環の内側・外側の半径 [km]
uniform sampler2D u_tex;              // 環の濃さ（外へ向かって）
uniform mat3 u_rot;                   // 環の座標 → 黄道座標
uniform float u_kmau;
uniform mat4 u_viewproj;
uniform float u_focal;                // 画面のたての半分 / tan(視野の半分) [px]
uniform float u_w;                    // この段の強さ
""" + LOGDEPTH_VS + """
out float v_a;
out float v_shade;
out float v_seed;
void main() {
    v_seed = a_off.x * 91.7 + a_off.y * 37.3;
    vec2 xy = u_cam.xy + (fract(a_off.xy - u_cam.xy / u_S) - 0.5) * u_S;
    vec3 p = vec3(xy, (a_off.z - 0.5) * 2.0 * u_thick);
    float r = length(xy);
    float t = (r - u_radii.x) / (u_radii.y - u_radii.x);
    float dens = (t > 0.0 && t < 1.0) ? texture(u_tex, vec2(t, 0.5)).a : 0.0;
    vec3 rel = p - u_cam;
    float dist = length(rel);
    // 箱のはし（くり返しの切れ目）と、遠すぎる粒はうすく
    float edge = 1.0 - smoothstep(0.30, 0.5, max(abs(rel.x), abs(rel.y)) / u_S);
    float keep = step(a_rnd.y, dens * 0.55);
    float size = u_S * 0.005 * (0.3 + 3.0 * pow(a_rnd.x, 5.0));
    vec3 w = u_rot * rel * u_kmau;
    gl_Position = u_viewproj * vec4(w, 1.0);
    v_logz = 1.0 + u_logc * gl_Position.w;
    float px = size / max(dist, 1e-6) * u_focal;
    gl_PointSize = clamp(px, 1.0, 90.0);
    v_a = keep * edge * u_w * clamp(px * px, 0.0, 1.0) * (0.55 + 0.45 * dens);
    v_shade = 0.75 + 0.5 * a_rnd.x;
}
"""

RINGP_FS = """#version 330 core
in float v_a;
in float v_shade;
in float v_seed;
""" + LOGDEPTH_FS + """
uniform vec3 u_sunv;                  // 太陽の向き（画面の右・上・手前）
uniform float u_lit;                  // 日なた（1）か、土星の影の中（小さい）か
out vec4 frag;
void main() {
    if (v_a < 0.004) discard;
    vec2 q = gl_PointCoord * 2.0 - 1.0;
    q.y = -q.y;
    float rr = dot(q, q);
    if (rr > 1.0) discard;
    writeDepth();
    // 氷の粒：少しごつごつした玉として照らす
    float bump = 0.18 * sin(q.x * 7.0 + v_seed) * cos(q.y * 6.0 + v_seed * 1.7) + 0.1 * sin((q.x + q.y) * 13.0 + v_seed * 3.1);
    if (rr > 0.82 + bump * 0.6) discard;                    // ふちもでこぼこ
    vec3 n = normalize(vec3(q + bump * 0.8, sqrt(max(1.0 - rr, 0.0))));
    float lam = max(dot(n, u_sunv), 0.0);
    vec3 ice = vec3(0.86, 0.82, 0.74) * v_shade;
    vec3 col = ice * (0.06 + 0.94 * lam * u_lit);
    frag = vec4(col, v_a);
}
"""
