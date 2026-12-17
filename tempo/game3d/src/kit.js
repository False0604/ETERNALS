// Street kit from the Blender to UE5 pipeline (tempo/env/blender/Scripts/export_web.py).
// GLBs carry geometry and material slot names only; materials are rebuilt here from kit.json,
// the same maps and parameters the Unreal material instances use.
import * as THREE from 'three'
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js'

const BASE = '/kit'
const loader = new GLTFLoader()
const texLoader = new THREE.TextureLoader()
const texCache = {}
let kit = null
const meshes = {}           // asset name -> [{ geometry, matName, matrix }]
const matCache = {}

function tex(file, srgb, anisotropy) {
  const key = file + srgb
  if (texCache[key]) return texCache[key]
  const t = texLoader.load(`${BASE}/textures/${file}`)
  t.flipY = false                         // glTF UVs have their origin top left
  t.wrapS = t.wrapT = THREE.RepeatWrapping
  t.colorSpace = srgb ? THREE.SRGBColorSpace : THREE.NoColorSpace
  t.anisotropy = anisotropy
  return (texCache[key] = t)
}

// Wet ground: same world-space mask as Blender and Unreal (32 m tile). Water darkens the surface
// and pulls roughness toward a mirror; the rest of the street is damp (roughness x 0.75).
function addWetness(mat, wetTex) {
  mat.onBeforeCompile = sh => {
    sh.uniforms.wetMap = { value: wetTex }
    sh.vertexShader = sh.vertexShader
      .replace('#include <common>', '#include <common>\nvarying vec3 vWPos;')
      .replace('#include <project_vertex>', `#include <project_vertex>
        vec4 kitWp = vec4(transformed, 1.0);
        #ifdef USE_INSTANCING
          kitWp = instanceMatrix * kitWp;
        #endif
        vWPos = (modelMatrix * kitWp).xyz;`)
    sh.fragmentShader = sh.fragmentShader
      .replace('#include <common>', '#include <common>\nvarying vec3 vWPos;\nuniform sampler2D wetMap;\nfloat kitWet;')
      .replace('#include <map_fragment>', `#include <map_fragment>
        kitWet = texture2D(wetMap, vec2(vWPos.x, -vWPos.z) / 32.0).r;
        diffuseColor.rgb *= mix(1.0, 0.55, kitWet);`)
      .replace('#include <roughnessmap_fragment>', `#include <roughnessmap_fragment>
        roughnessFactor = mix(roughnessFactor, 0.04, kitWet) * 0.75;`)
  }
  mat.customProgramCacheKey = () => 'kitWet'
}

function makeMaterial(name, env) {
  if (matCache[name]) return matCache[name]
  const s = kit.materials[name]
  if (!s) return new THREE.MeshStandardMaterial({ color: 0xff00ff })
  const m = s.maps || {}
  let mat
  const surface = ['M_Master_Surface', 'M_Master_Masked', 'M_Master_Decal'].includes(s.master)
  if (name === 'M_Render_Dark' || name === 'M_Void') {
    // inside window rooms and drain sumps: never lit by anything that matters, so skip lighting
    mat = new THREE.MeshBasicMaterial({ color: name === 'M_Void' ? 0x020202 : 0x0d0c0b })
  } else if (surface) {
    mat = new THREE.MeshStandardMaterial({ envMap: env, envMapIntensity: 0.55 })
    if (m.BC) mat.map = tex(m.BC, true, 8)
    if (m.ORM) {
      const orm = tex(m.ORM, false, 8)
      mat.aoMap = orm
      mat.aoMapIntensity = 0.8
      mat.roughnessMap = orm
      mat.metalnessMap = orm
      mat.metalness = 1
      mat.roughness = s.rough_mul || 1
    } else {
      mat.roughness = s.rough ?? 0.6
      mat.metalness = 0
    }
    if (m.N) mat.normalMap = tex(m.N, false, 8)
    if (s.tint) mat.color.setRGB(...s.tint, THREE.SRGBColorSpace)
    else if (s.color && !m.BC) mat.color.setRGB(...s.color, THREE.SRGBColorSpace)
    if (s.master === 'M_Master_Masked') { mat.alphaTest = 0.5; mat.transparent = false }
    if (s.master === 'M_Master_Decal') {
      Object.assign(mat, { transparent: true, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -4,
                           polygonOffsetUnits: -4, metalness: 0 })
      mat.metalnessMap = null
    }
    if (s.wet) addWetness(mat, tex(kit.materials._wetness, false, 1))
    // shop rooms: most have no real light in three.js, so fake the bounce from their ceiling panels
    if (name === 'M_Render_Interior') { mat.emissive.setRGB(0.16, 0.13, 0.1); mat.emissiveMap = mat.map }
  } else if (s.master === 'M_Master_Glass') {
    // unlit: a faint reflection of the neon environment over whatever is behind. Lit glass was the
    // single most expensive thing on screen (large overlapping transparent panes x every light).
    mat = new THREE.MeshBasicMaterial({ color: 0x1a2024, envMap: env, reflectivity: 0.35, transparent: true,
                                        opacity: 0.2, depthWrite: false })
  } else if (s.master === 'M_Master_Interior') {
    // unlit room card: lit flats show the emissive room, dark flats a dim copy of the base colour
    mat = s.emit
      ? new THREE.MeshBasicMaterial({ map: tex(m.E, true, 4), color: 0xd8d0c4 })
      : new THREE.MeshBasicMaterial({ map: tex(m.BC, true, 4), color: 0x0c0c0e })
  } else if (s.master === 'M_Master_Emissive') {
    // light sources do not need lighting; Blender strengths are compressed so only real sources bloom
    const k = Math.min(0.6 + Math.sqrt(s.emit || 1) * 0.55, 4)
    mat = new THREE.MeshBasicMaterial({ map: m.E ? tex(m.E, true, 4) : null })
    mat.color.setRGB(...s.color, THREE.SRGBColorSpace).multiplyScalar(k)
  } else {
    mat = new THREE.MeshStandardMaterial({ color: 0x808080 })
  }
  mat.name = name
  return (matCache[name] = mat)
}

export async function loadKit(onProgress) {
  if (kit) return kit
  kit = await (await fetch(`${BASE}/kit.json`)).json()
  let n = 0
  await Promise.all(kit.models.map(name => new Promise((res, rej) => {
    loader.load(`${BASE}/models/${name}.glb`, g => {
      g.scene.updateMatrixWorld(true)
      const parts = []
      g.scene.traverse(o => {
        if (o.isMesh) parts.push({ geometry: o.geometry, matName: o.material.name, matrix: o.matrixWorld.clone() })
      })
      meshes[name] = parts
      onProgress?.(++n, kit.models.length)
      res()
    }, undefined, rej)
  })))
  return kit
}

// Builds every kit placement as instanced meshes (one draw per asset + material set + slot).
export function buildKitStatic(scene, env) {
  const groups = {}
  for (const it of kit.instances) {
    const key = it.a + '|' + JSON.stringify(it.o || {})
    ;(groups[key] ||= { a: it.a, o: it.o || {}, mats: [] }).mats.push(
      new THREE.Matrix4().compose(new THREE.Vector3(...it.p),
        new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), it.r), new THREE.Vector3(1, 1, 1)))
  }
  const tmp = new THREE.Matrix4()
  let draws = 0
  for (const g of Object.values(groups)) {
    for (const part of meshes[g.a] || []) {
      const matName = g.o[part.matName] || part.matName
      const inst = new THREE.InstancedMesh(part.geometry, makeMaterial(matName, env), g.mats.length)
      g.mats.forEach((m, i) => inst.setMatrixAt(i, tmp.multiplyMatrices(m, part.matrix)))
      inst.computeBoundingSphere()
      inst.matrixAutoUpdate = false
      if (matName.startsWith('M_Decal')) inst.renderOrder = 1
      if (matName === 'M_Glass') inst.renderOrder = 2
      scene.add(inst)
      draws++
    }
  }

  // practical lights: the five street lights and the two lit signs. three.js shades every light on
  // every pixel, so shop panels and the display stay emissive only (rooms fake their bounce).
  for (const l of kit.lights) {
    if (l.role === 'L_Shop' || l.role === 'L_Display') continue
    const col = new THREE.Color().setRGB(...l.color, THREE.SRGBColorSpace)
    let light
    if (l.type === 'spot') {
      light = new THREE.SpotLight(col, l.intensity, l.distance, THREE.MathUtils.degToRad(l.angle), l.penumbra, 2)
      light.target.position.set(l.p[0] + l.d[0], l.p[1] + l.d[1], l.p[2] + l.d[2])
      scene.add(light.target)
    } else {
      light = new THREE.PointLight(col, l.intensity, l.distance, 2)
    }
    light.position.set(...l.p)
    scene.add(light)
  }
  return { colliders: kit.colliders, cameras: kit.cameras, bounds: kit.bounds, draws }
}
