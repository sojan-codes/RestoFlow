import { useEffect, useRef, useState } from 'react'
import {
  AmbientLight,
  BoxGeometry,
  CanvasTexture,
  Color,
  CylinderGeometry,
  DirectionalLight,
  Group,
  Mesh,
  MeshStandardMaterial,
  PCFShadowMap,
  PerspectiveCamera,
  PlaneGeometry,
  Raycaster,
  Scene as ThreeScene,
  SphereGeometry,
  Sprite,
  SpriteMaterial,
  Vector2,
  WebGLRenderer,
  type BufferGeometry,
  type Object3D,
} from 'three'
import { OrbitControls } from 'three/addons/controls/OrbitControls.js'

import type { Schemas } from '../../api/client'
import { isTable, KINDS, seatSpots, type Look, type Room, type Thing } from '../../lib/floor'
import { Notice } from '../ui'

type Table = Schemas['DiningTable']

/** Walls are cut low, so that one can look into the room. */
const CUT = 85

interface Props {
  room: Room
  tables: Table[]
  look?: (table: Table) => Look
  onPick?: (table: Table) => void
  label: string
}

/** The same plan in three dimensions. Turn it with the mouse or one finger, zoom with two. */
export default function Scene({ room, tables, look, onPick, label }: Props) {
  const box = useRef<HTMLDivElement>(null)
  const show = useRef<((content: Group) => void) | null>(null)
  const pick = useRef(onPick)
  const [broken, setBroken] = useState(false)
  useEffect(() => {
    pick.current = onPick
  }, [onPick])

  const { width, depth } = room
  useEffect(() => {
    const place = box.current!
    let renderer: WebGLRenderer
    try {
      renderer = new WebGLRenderer({ antialias: true })
    } catch {
      setBroken(true) // Some older devices and remote desktops have no WebGL.
      return
    }
    const scene = new ThreeScene()
    scene.background = new Color('#e9efea')
    renderer.shadowMap.enabled = true
    renderer.shadowMap.type = PCFShadowMap
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2))
    renderer.domElement.style.display = 'block'
    place.append(renderer.domElement)

    const size = Math.max(width, depth)
    const camera = new PerspectiveCamera(40, 1, 10, size * 12)
    camera.position.set(width * 0.25, size * 0.95, depth * 0.5 + size * 0.85)
    const controls = new OrbitControls(camera, renderer.domElement)
    controls.target.set(0, 0, 0)
    controls.maxPolarAngle = Math.PI / 2.15 // Not from below the floor.
    controls.minDistance = 200
    controls.maxDistance = size * 4

    const sun = new DirectionalLight('#fff3dd', 2.4)
    sun.position.set(-size * 0.5, size, size * 0.4)
    sun.castShadow = true
    sun.shadow.mapSize.set(2048, 2048)
    sun.shadow.bias = -0.0005
    Object.assign(sun.shadow.camera, {
      left: -size,
      right: size,
      top: size,
      bottom: -size,
      near: 1,
      far: size * 3,
    })
    scene.add(new AmbientLight('#eaf2ff', 1.5), sun)

    let content: Group | null = null
    let waiting = 0
    // Drawn only when something changed, so a screen that shows this all day stays cool.
    const draw = () => {
      waiting ||= requestAnimationFrame(() => {
        waiting = 0
        renderer.render(scene, camera)
      })
    }
    show.current = (next) => {
      if (content) {
        scene.remove(content)
        release(content)
      }
      content = next
      scene.add(next)
      draw()
    }
    controls.addEventListener('change', draw)
    const watcher = new ResizeObserver(([entry]) => {
      const { width: w, height: h } = entry!.contentRect
      if (!w || !h) return
      renderer.setSize(w, h)
      camera.aspect = w / h
      camera.updateProjectionMatrix()
      draw()
    })
    watcher.observe(place)

    // A press that turns the view is not a press on a table.
    let pressed = { x: 0, y: 0 }
    const down = (event: PointerEvent) => {
      pressed = { x: event.clientX, y: event.clientY }
    }
    const up = (event: PointerEvent) => {
      if (Math.hypot(event.clientX - pressed.x, event.clientY - pressed.y) > 6 || !content) return
      const bounds = renderer.domElement.getBoundingClientRect()
      const ray = new Raycaster()
      ray.setFromCamera(
        new Vector2(
          ((event.clientX - bounds.left) / bounds.width) * 2 - 1,
          1 - ((event.clientY - bounds.top) / bounds.height) * 2,
        ),
        camera,
      )
      let found: Object3D | null = ray.intersectObject(content, true)[0]?.object ?? null
      while (found && !found.userData.table) found = found.parent
      if (found) pick.current?.(found.userData.table as Table)
    }
    renderer.domElement.addEventListener('pointerdown', down)
    renderer.domElement.addEventListener('pointerup', up)

    return () => {
      show.current = null
      watcher.disconnect()
      cancelAnimationFrame(waiting)
      controls.dispose()
      if (content) release(content)
      renderer.dispose()
      renderer.domElement.remove()
    }
  }, [width, depth])

  useEffect(() => {
    show.current?.(build({ width, depth, objects: room.objects }, tables, look))
  }, [width, depth, room.objects, tables, look])

  if (broken) {
    return <Notice>This device cannot show the plan in 3D. The plan from above still works.</Notice>
  }
  return (
    <div
      ref={box}
      role="img"
      aria-label={label}
      className="contain-inline-size h-[min(72dvh,42rem)] w-full cursor-grab touch-none overflow-hidden rounded-lg active:cursor-grabbing"
    />
  )
}

/** Three.js keeps geometry on the graphics card until it is told otherwise. */
function release(content: Object3D) {
  content.traverse((entry) => {
    const { geometry, material } = entry as Mesh
    geometry?.dispose()
    if (material && !Array.isArray(material)) {
      ;(material as SpriteMaterial).map?.dispose()
      material.dispose()
    }
  })
}

function solid(shape: BufferGeometry, color: string, height: number, opacity = 1) {
  const mesh = new Mesh(
    shape,
    new MeshStandardMaterial({ color, roughness: 0.75, opacity, transparent: opacity < 1 }),
  )
  mesh.position.y = height
  mesh.castShadow = opacity === 1
  mesh.receiveShadow = true
  return mesh
}

function build(room: Room, tables: Table[], look?: (table: Table) => Look) {
  const all = new Group()
  const floor = solid(new BoxGeometry(room.width, 6, room.depth), '#d9c7a8', -3)
  floor.castShadow = false
  const ground = solid(new PlaneGeometry(room.width * 6, room.depth * 6), '#dfe7e1', -7)
  ground.rotation.x = -Math.PI / 2
  ground.castShadow = false
  all.add(floor, ground)
  for (const thing of room.objects) {
    const table = tables.find((entry) => entry.id === thing.table_id)
    if (isTable(thing) && !table) continue
    const part = new Group()
    part.position.set(thing.x - room.width / 2, 0, thing.y - room.depth / 2)
    part.rotation.y = (-(thing.rotation ?? 0) * Math.PI) / 180
    if (table) {
      part.add(...tableParts(thing, table, look?.(table)))
      part.userData.table = table
    } else {
      part.add(...thingParts(thing))
    }
    all.add(part)
  }
  return all
}

function tableParts(thing: Thing, table: Table, look?: Look): Object3D[] {
  const { width, depth, kind } = thing
  const { height, color } = KINDS[kind]
  const top =
    kind === 'round_table'
      ? solid(new CylinderGeometry(width / 2, width / 2, 5, 40), look?.fill ?? color, height)
      : solid(new BoxGeometry(width, 5, depth), look?.fill ?? color, height)
  if (kind === 'round_table') top.scale.z = depth / width
  const leg = solid(new CylinderGeometry(4, 4, height, 12), '#4a4a46', height / 2)
  const foot = solid(new CylinderGeometry(20, 22, 3, 20), '#4a4a46', 1.5)
  const chairs = seatSpots(thing, table.seats).map((spot) => {
    const chair = new Group()
    const back = solid(new BoxGeometry(36, 42, 4), '#7c5f43', 66)
    back.position.z = -16
    chair.add(solid(new BoxGeometry(36, 5, 36), '#9a7753', 45), back)
    for (const [x, z] of [[-15, -15], [15, -15], [-15, 15], [15, 15]] as const) {
      const stick = solid(new CylinderGeometry(1.8, 1.8, 43, 6), '#5d4630', 21.5)
      stick.position.x = x
      stick.position.z = z
      chair.add(stick)
    }
    chair.position.set(spot.x * 1.06, 0, spot.y * 1.06)
    chair.rotation.y = (-spot.angle * Math.PI) / 180
    return chair
  })
  const sign = nameSign(table.label, look?.note)
  sign.position.y = height + 62
  return [top, leg, foot, ...chairs, sign]
}

function thingParts(thing: Thing): Object3D[] {
  const { width, depth, kind } = thing
  const { color, label } = KINDS[kind]
  const height = Math.min(KINDS[kind].height, CUT)
  switch (kind) {
    case 'plant':
      return [
        solid(new CylinderGeometry(width / 3, width / 4, 35, 20), '#b5654a', 17.5),
        solid(new SphereGeometry(width / 1.7, 18, 14), color, 70),
        solid(new SphereGeometry(width / 2.4, 18, 14), '#69b57c', 98),
      ]
    case 'door':
      return [solid(new BoxGeometry(width, 4, depth), color, 2)] // An opening with a threshold.
    case 'window':
      return [
        solid(new BoxGeometry(width, 30, depth), '#51605a', 15),
        solid(new BoxGeometry(width, CUT - 30, depth / 3), color, 30 + (CUT - 30) / 2, 0.45),
      ]
    case 'sofa': {
      const back = solid(new BoxGeometry(width, 85, 16), color, 42.5)
      back.position.z = -depth / 2 + 8
      return [solid(new BoxGeometry(width, 42, depth), color, 21), back]
    }
    case 'stairs': {
      const steps = Math.max(Math.floor(depth / 30), 2)
      return Array.from({ length: steps }, (_, index) => {
        const tall = ((index + 1) / steps) * height
        const step = solid(new BoxGeometry(width, tall, depth / steps), color, tall / 2)
        step.position.z = depth / 2 - (index + 0.5) * (depth / steps)
        return step
      })
    }
    case 'text': {
      const sign = nameSign(thing.label || label)
      sign.position.y = 40
      return [sign]
    }
    case 'toilet':
    case 'kitchen': {
      const sign = nameSign(thing.label || label)
      sign.position.y = height + 40
      return [solid(new BoxGeometry(width, height, depth), color, height / 2), sign]
    }
    default:
      return [solid(new BoxGeometry(width, height, depth), color, height / 2)]
  }
}

/** A small sign that always faces the person looking. */
function nameSign(name: string, note?: string) {
  const canvas = document.createElement('canvas')
  canvas.width = 384
  canvas.height = note ? 160 : 104
  const pen = canvas.getContext('2d')!
  pen.font = '700 64px "Figtree Variable", sans-serif'
  const nameWidth = pen.measureText(name).width
  pen.font = '600 38px "Figtree Variable", sans-serif'
  const wide = Math.min(Math.max(nameWidth, note ? pen.measureText(note).width : 0) + 56, 384)
  pen.fillStyle = 'rgb(255 255 255 / 0.94)'
  pen.beginPath()
  pen.roundRect((384 - wide) / 2, 2, wide, canvas.height - 4, 26)
  pen.fill()
  pen.textAlign = 'center'
  pen.textBaseline = 'middle'
  pen.fillStyle = '#15211c'
  pen.font = '700 64px "Figtree Variable", sans-serif'
  pen.fillText(name, 192, 54, 350)
  if (note) {
    pen.fillStyle = '#586860'
    pen.font = '600 38px "Figtree Variable", sans-serif'
    pen.fillText(note, 192, 118, 350)
  }
  const sign = new Sprite(new SpriteMaterial({ map: new CanvasTexture(canvas) }))
  sign.scale.set(110, (110 * canvas.height) / canvas.width, 1)
  return sign
}
