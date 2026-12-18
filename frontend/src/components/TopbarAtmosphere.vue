<script setup lang="ts">
/**
 * 顶栏氛围层：星尘 / 雪花 / 细雨 / 极光 / 氛围 / 圣诞，纯 CSS 动画 + transform/opacity。
 * 刻意不用定时器或逐帧计算：粒子只在挂载时随机生成一次，之后交给合成层跑，
 * 组件卸载时 DOM 一起销毁，动画随之停止，无额外资源需要手动清理。
 */
import { computed, ref, watch } from 'vue'

type AtmosphereTheme = 'stars' | 'snow' | 'rain' | 'aurora' | 'ambient' | 'christmas' | 'off'

const props = withDefaults(
  defineProps<{
    theme?: AtmosphereTheme
    /** 雪花数量，默认克制，避免变成暴风雪 */
    snowCount?: number
    /** 雨丝数量 */
    rainCount?: number
  }>(),
  {
    theme: 'stars',
    snowCount: 20,
    rainCount: 30
  }
)

interface Flake {
  id: number
  top: number
  left: number
  size: number
  opacity: number
  duration: number
  delay: number
  sway: number
  swayDuration: number
  swayDelay: number
  spinDuration: number
  spinDelay: number
  rotate: number
}

interface Drop {
  id: number
  top: number
  left: number
  length: number
  width: number
  opacity: number
  duration: number
  delay: number
  tilt: number
  drift: number
}

interface Star {
  id: number
  top: number
  left: number
  size: number
  opacity: number
  twinkle: number
  twinkleDelay: number
  x1: number
  y1: number
  x2: number
  y2: number
  drift: number
  driftDelay: number
}

interface Meteor {
  top: number
  left: number
  length: number
  tilt: number
  dx: number
  dy: number
  duration: number
  delay: number
}

interface Sparkle {
  id: number
  top: number
  left: number
  size: number
  duration: number
  delay: number
}

type ShapeKind = 'ring' | 'star' | 'starline' | 'heart' | 'cross'

interface Shape {
  id: number
  kind: ShapeKind
  top: number
  left: number
  size: number
  opacity: number
  drift: number
  driftDelay: number
  x1: number
  y1: number
  x2: number
  y2: number
  rotate: number
  spin: number
}

const rand = (min: number, max: number) => min + Math.random() * (max - min)
const round = (value: number) => Math.round(value * 100) / 100

/* 雪花：外层匀速下落，内层做小幅、长周期的摆动和自转。
   摆动幅度要远小于下落速度，否则会像羽毛一样左右横飘、看着像悬停。 */
const createFlakes = (count: number): Flake[] => {
  const slot = 72 / count
  return Array.from({ length: count }, (_, index) => {
    const duration = round(rand(7, 11))
    const swayDuration = round(rand(7, 11))
    const spinDuration = round(rand(16, 24))
    return {
      id: index,
      top: round(rand(-8, 100)),
      left: round(slot * (index + rand(0.12, 0.88))),
      size: round(rand(10, 17)),
      opacity: round(rand(0.5, 0.92)),
      duration,
      delay: round(-rand(0, duration)),
      sway: round(rand(4, 9)),
      swayDuration,
      swayDelay: round(-rand(0, swayDuration)),
      spinDuration,
      spinDelay: round(-rand(0, spinDuration)),
      rotate: round(rand(0, 360))
    }
  })
}

/* 细雨：统一风向和流速区间，避免每条雨丝各飘各的、看起来乱 */
const createDrops = (count: number): Drop[] => {
  const slot = 72 / count
  return Array.from({ length: count }, (_, index) => {
    const tilt = round(rand(9, 13))
    const duration = round(rand(1.5, 2.1))
    return {
      id: index,
      top: round(rand(-4, 100)),
      left: round(slot * (index + rand(0.1, 0.9))),
      length: round(rand(10, 15)),
      width: round(rand(2.2, 3)),
      opacity: round(rand(0.55, 0.78)),
      duration,
      delay: round(-rand(0, duration)),
      tilt,
      drift: round(-120 * Math.tan((tilt * Math.PI) / 180))
    }
  })
}

/* 星尘：位置完全随机撒点（不再按槽位均匀铺开），尺寸/亮度分成小暗星与少量亮星，
   每颗都有自己的明暗节奏和两个随机漂移落点，避免看起来像按格子排列 */
const createStars = (count: number): Star[] => {
  const list = Array.from({ length: count }, (_, index) => {
    const drift = round(rand(5.5, 11.5))
    const bright = Math.random() < 0.28
    return {
      id: index,
      top: round(rand(4, 94)),
      left: round(rand(2, 70)),
      size: round(bright ? rand(2.8, 3.9) : rand(1.5, 2.7)),
      opacity: round(bright ? rand(0.86, 1) : rand(0.5, 0.85)),
      twinkle: round(rand(1.6, 4.8)),
      twinkleDelay: round(-rand(0, 5)),
      x1: round(rand(-24, 24)),
      y1: round(rand(-14, 14)),
      x2: round(rand(-24, 24)),
      y2: round(rand(-14, 14)),
      drift,
      driftDelay: round(-rand(0, drift))
    }
  })
  /* 找出运动最快、闪得最急、幅度最大的那一颗，单独收一点力度，避免它格外抢眼 */
  const hotScore = (star: Star) =>
    (11.5 - star.drift) / 6 +
    (4.8 - star.twinkle) / 3.2 +
    (Math.abs(star.x1) + Math.abs(star.y1) + Math.abs(star.x2) + Math.abs(star.y2)) / 76
  const hottestIndex = list.reduce(
    (best, star, index) => (hotScore(star) > hotScore(list[best]) ? index : best),
    0
  )
  const hottest = list[hottestIndex]
  list[hottestIndex] = {
    ...hottest,
    twinkle: round(hottest.twinkle * 1.3),
    drift: round(hottest.drift * 1.3),
    x1: round(hottest.x1 * 0.7),
    y1: round(hottest.y1 * 0.7),
    x2: round(hottest.x2 * 0.7),
    y2: round(hottest.y2 * 0.7),
    opacity: round(hottest.opacity * 0.9)
  }
  return list
}

/* 四角星光位置/大小/节奏也随机，每次进入星尘都是新布局 */
const createSparkles = (count: number): Sparkle[] =>
  Array.from({ length: count }, (_, index) => {
    const duration = round(rand(3.6, 6.4))
    return {
      id: index,
      top: round(rand(6, 88)),
      left: round(rand(3, 39)),
      size: round(rand(6, 12)),
      duration,
      delay: round(-rand(0, duration))
    }
  })

const STAR_COUNT = 18
const SPARKLE_COUNT = 4
/** 圣诞主题的雪花数量：比纯雪花主题少一些，避免把小屋场景盖住 */
const XMAS_FLAKE_COUNT = 14
/** 暖色星尘：复用星尘的随机漂移数据，只换暖色渲染 */
const XMAS_DUST_COUNT = 16
/** 飘落彩带：复用雪花的下落/摆动/自转数据，只换形状与配色 */
const XMAS_CONFETTI_COUNT = 9
const flakes = ref(createFlakes(props.snowCount))
const xmasFlakes = ref(createFlakes(XMAS_FLAKE_COUNT))
const xmasDust = ref(createStars(XMAS_DUST_COUNT))
const xmasConfetti = ref(createFlakes(XMAS_CONFETTI_COUNT))
const drops = ref(createDrops(props.rainCount))
const stars = ref(createStars(STAR_COUNT))
const sparkles = ref(createSparkles(SPARKLE_COUNT))

/* ——— 圣诞挂饰：从顶栏上沿垂下的细线 + 挂件，缓慢左右摆 ——— */
type OrnamentKind = 'bell' | 'ball' | 'gift' | 'sock' | 'candy'

interface Ornament {
  id: number
  kind: OrnamentKind
  side: 'left' | 'right'
  /** 与顶栏中线的距离（px）：中间 340px 留给小屋场景，两侧才挂东西 */
  offset: number
  /** 窄屏放不下时隐藏 */
  far: boolean
  /** 细线长度（px） */
  drop: number
  size: number
  swayDuration: number
  swayDelay: number
}

const ORNAMENT_KINDS: OrnamentKind[] = ['bell', 'ball', 'gift', 'sock', 'candy']

/* 以中线为基准向两侧排开：左侧多挂几串，右侧避开顶栏操作按钮；细线长短错落，避免齐刷刷一排 */
const ORNAMENT_SPOTS: Array<{ side: 'left' | 'right'; offset: number; far: boolean }> = [
  { side: 'left', offset: 240, far: false },
  { side: 'left', offset: 320, far: false },
  { side: 'left', offset: 400, far: false },
  { side: 'left', offset: 480, far: true },
  { side: 'left', offset: 560, far: true },
  { side: 'right', offset: 380, far: false },
  { side: 'right', offset: 450, far: false },
  { side: 'right', offset: 520, far: true }
]

const createOrnaments = (): Ornament[] =>
  ORNAMENT_SPOTS.map((spot, index) => {
    const swayDuration = round(rand(3.2, 5.4))
    return {
      id: index,
      kind: ORNAMENT_KINDS[index % ORNAMENT_KINDS.length],
      side: spot.side,
      offset: round(spot.offset + rand(-18, 18)),
      far: spot.far,
      drop: round(rand(5, 15)),
      size: round(rand(11, 15)),
      swayDuration,
      swayDelay: round(-rand(0, swayDuration))
    }
  })

const ornaments = ref(createOrnaments())

const ornamentStyle = (ornament: Ornament) => ({
  '--off': `${ornament.offset}px`,
  '--drop': `${ornament.drop}px`,
  '--size': `${ornament.size}px`,
  '--sway-dur': `${ornament.swayDuration}s`,
  '--sway-delay': `${ornament.swayDelay}s`
})

/* 氛围形粒子：圆环、实心星、空心星混排，尺寸偏大、透明度偏低，单独成主题 */
function shuffle<T>(items: T[]): T[] {
  const list = [...items]
  for (let i = list.length - 1; i > 0; i -= 1) {
    const j = Math.floor(Math.random() * (i + 1))
    const temp = list[i]
    list[i] = list[j]
    list[j] = temp
  }
  return list
}

/* 形粒子摆放时的简易碰撞检测：把 % 坐标换算成参考像素，圆与圆不相交才算空位。
   顶栏实际宽度不方便逐帧测量，用 1200×56 的参考画布近似即可，配合一点间距余量足够避免明显重叠。 */
const REF_WIDTH = 1200
const REF_HEIGHT = 56
const SAFE_GAP = 14

const spotFree = (top: number, left: number, size: number, others: Shape[]) =>
  others.every((other) => {
    const dx = ((left - other.left) / 100) * REF_WIDTH
    const dy = ((top - other.top) / 100) * REF_HEIGHT
    const minDistance = (size + other.size) / 2 + SAFE_GAP
    return Math.hypot(dx, dy) >= minDistance
  })

const pickSpot = (size: number, others: Shape[], fallbackLeft: number) => {
  let top = round(rand(8, 86))
  let left = round(fallbackLeft)
  for (let attempt = 0; attempt < 24 && !spotFree(top, left, size, others); attempt += 1) {
    top = round(rand(8, 86))
    left = round(rand(3, 70))
  }
  return { top, left }
}

const createShapes = (count: number): Shape[] => {
  const base: ShapeKind[] = ['ring', 'star', 'starline', 'heart', 'cross']
  const kinds = shuffle(
    Array.from({ length: count }, (_, index) => base[index % base.length])
  )
  const slot = 70 / count
  const placed: Shape[] = []
  kinds.forEach((kind, index) => {
    const drift = round(rand(7, 13))
    const size = round(
      kind === 'ring' ? rand(12, 20) : kind === 'cross' ? rand(9, 13) : rand(10, 16)
    )
    /* 爱心倒过来就不像爱心了：固定直立，不参与随机初始角和自转 */
    const upright = kind === 'heart'
    const { top, left } = pickSpot(size, placed, slot * (index + rand(0.15, 0.85)))
    placed.push({
      id: index,
      kind,
      top,
      left,
      size,
      opacity: round(rand(0.6, 0.86)),
      drift,
      driftDelay: round(-rand(0, drift)),
      x1: round(rand(-22, 22)),
      y1: round(rand(-12, 12)),
      x2: round(rand(-22, 22)),
      y2: round(rand(-12, 12)),
      rotate: upright ? 0 : round(rand(0, 360)),
      spin: upright ? 0 : round(rand(-120, 120))
    })
  })
  return placed
}

const shapes = ref(createShapes(15))

/* 每颗形粒子一轮呼吸结束时换一个随机位置，换之前同样做碰撞检测 */
const respawnShape = (id: number) => {
  const current = shapes.value.find((shape) => shape.id === id)
  if (!current) return
  const others = shapes.value.filter((shape) => shape.id !== id)
  const { top, left } = pickSpot(current.size, others, rand(3, 70))
  shapes.value = shapes.value.map((shape) =>
    shape.id === id ? { ...shape, top, left } : shape
  )
}

/* 流星：每 ~20s 划过一颗，切进星尘时另有一颗立即划过。
   SHOW_METEOR 控制是否还有循环，METEOR_CYCLE 越大出现越少。 */
const SHOW_METEOR = true
const METEOR_CYCLE = 20

const randomMeteor = (): Meteor => {
  const tilt = round(rand(6, 18))
  const run = round(rand(150, 200))
  const radians = (tilt * Math.PI) / 180
  return {
    top: round(rand(4, 30)),
    left: round(rand(3, 36)),
    length: round(rand(64, 100)),
    tilt,
    dx: round(Math.cos(radians) * run),
    dy: round(Math.sin(radians) * run),
    duration: METEOR_CYCLE,
    /* 0 延迟：第一次出现约在 22s 后，避免和切入时的即兴流星撞在一起 */
    delay: 0
  }
}

const meteor = ref(randomMeteor())

/* 一轮播完换参数，但沿用原延迟，避免相位跳变 */
const rollMeteor = () => {
  const delay = meteor.value.delay
  meteor.value = { ...randomMeteor(), delay }
}

/* 每次切进雪花/细雨/星尘/氛围/圣诞都重新掷一次点，观感不重样 */
watch(
  () => props.theme,
  (theme) => {
    if (theme === 'snow') flakes.value = createFlakes(props.snowCount)
    else if (theme === 'christmas') {
      xmasFlakes.value = createFlakes(XMAS_FLAKE_COUNT)
      xmasDust.value = createStars(XMAS_DUST_COUNT)
      xmasConfetti.value = createFlakes(XMAS_CONFETTI_COUNT)
      ornaments.value = createOrnaments()
    }
    else if (theme === 'rain') drops.value = createDrops(props.rainCount)
    else if (theme === 'ambient') shapes.value = createShapes(15)
    else if (theme === 'stars') {
      stars.value = createStars(STAR_COUNT)
      sparkles.value = createSparkles(SPARKLE_COUNT)
      meteor.value = randomMeteor()
    }
  }
)


const flakeStyle = (flake: Flake) => ({
  '--left': `${flake.left}%`,
  '--top': `${flake.top}%`,
  '--size': `${flake.size}px`,
  '--op': `${flake.opacity}`,
  '--dur': `${flake.duration}s`,
  '--delay': `${flake.delay}s`,
  '--sway': `${flake.sway}px`,
  '--sway-dur': `${flake.swayDuration}s`,
  '--sway-delay': `${flake.swayDelay}s`,
  '--spin-dur': `${flake.spinDuration}s`,
  '--spin-delay': `${flake.spinDelay}s`,
  '--r0': `${flake.rotate}deg`
})

const dropStyle = (drop: Drop) => ({
  '--left': `${drop.left}%`,
  '--top': `${drop.top}%`,
  '--len': `${drop.length}px`,
  '--w': `${drop.width}px`,
  '--op': `${drop.opacity}`,
  '--dur': `${drop.duration}s`,
  '--delay': `${drop.delay}s`,
  '--tilt': `${drop.tilt}deg`,
  '--drift': `${drop.drift}px`
})

const starStyle = (star: Star) => ({
  '--left': `${star.left}%`,
  '--top': `${star.top}%`,
  '--size': `${star.size}px`,
  '--op': `${star.opacity}`,
  '--tw': `${star.twinkle}s`,
  '--tw-delay': `${star.twinkleDelay}s`,
  '--dx1': `${star.x1}px`,
  '--dy1': `${star.y1}px`,
  '--dx2': `${star.x2}px`,
  '--dy2': `${star.y2}px`,
  '--dr': `${star.drift}s`,
  '--dr-delay': `${star.driftDelay}s`
})

const sparkleStyle = (sparkle: Sparkle) => ({
  '--left': `${sparkle.left}%`,
  '--top': `${sparkle.top}%`,
  '--size': `${sparkle.size}px`,
  '--dur': `${sparkle.duration}s`,
  '--delay': `${sparkle.delay}s`
})

const shapeStyle = (shape: Shape) => ({
  '--top': `${shape.top}%`,
  '--left': `${shape.left}%`,
  '--size': `${shape.size}px`,
  '--op': `${shape.opacity}`,
  '--dr': `${shape.drift}s`,
  '--dr-delay': `${shape.driftDelay}s`,
  '--dx1': `${shape.x1}px`,
  '--dy1': `${shape.y1}px`,
  '--dx2': `${shape.x2}px`,
  '--dy2': `${shape.y2}px`,
  '--r0': `${shape.rotate}deg`,
  '--spin': `${shape.spin}deg`
})

const meteorStyle = (item: Meteor) => ({
  '--top': `${item.top}%`,
  '--left': `${item.left}%`,
  '--len': `${item.length}px`,
  '--tilt': `${item.tilt}deg`,
  '--dx': `${item.dx}px`,
  '--dy': `${item.dy}px`,
  '--dur': `${item.duration}s`,
  '--delay': `${item.delay}s`
})

const current = computed(() => (props.theme === 'off' ? '' : props.theme))
</script>

<template>
  <div class="topbar-atmosphere" :class="current ? `is-${current}` : ''" aria-hidden="true">
    <div class="atm-field">
      <Transition name="atm-fade" mode="out-in">
        <div v-if="current === 'snow'" key="snow" class="atm-layer">
          <span
            v-for="flake in flakes"
            :key="flake.id"
            class="atm-snow"
            :style="flakeStyle(flake)"
          >
            <i class="atm-snow-flake"></i>
          </span>
        </div>

        <div v-else-if="current === 'rain'" key="rain" class="atm-layer">
          <i
            v-for="drop in drops"
            :key="drop.id"
            class="atm-particle atm-drop"
            :style="dropStyle(drop)"
          ></i>
        </div>

        <div v-else-if="current === 'aurora'" key="aurora" class="atm-layer">
          <i class="atm-aurora-band b1"></i>
          <i class="atm-aurora-band b2"></i>
        </div>

        <div v-else-if="current === 'christmas'" key="christmas" class="atm-layer">
          <i class="atm-aurora-band atm-xmas-band b1"></i>
          <i class="atm-aurora-band atm-xmas-band b2"></i>

          <!-- 顶部圣诞飘带：两条柔和波浪丝带横贯顶栏，缓慢左右游走 -->
          <svg
            class="atm-xmas-ribbon"
            viewBox="0 0 400 18"
            preserveAspectRatio="none"
            aria-hidden="true"
          >
            <defs>
              <linearGradient id="xmas-ribbon" x1="0" y1="0" x2="1" y2="0">
                <stop offset="0" stop-color="#a9d2f6" stop-opacity="0" />
                <stop offset="0.22" stop-color="#a9d2f6" stop-opacity=".9" />
                <stop offset="0.5" stop-color="#ffd591" stop-opacity=".95" />
                <stop offset="0.78" stop-color="#9adcc6" stop-opacity=".9" />
                <stop offset="1" stop-color="#9adcc6" stop-opacity="0" />
              </linearGradient>
            </defs>
            <path
              d="M0 6C40 -2 80 14 120 6S200 -2 240 6 320 14 360 6 400 2 400 2"
              fill="none"
              stroke="url(#xmas-ribbon)"
              stroke-width="1.5"
              stroke-linecap="round"
            />
            <path
              d="M0 12C50 17 90 4 140 12S220 18 270 12 350 5 400 12"
              fill="none"
              stroke="url(#xmas-ribbon)"
              stroke-width="1"
              stroke-linecap="round"
              opacity=".6"
            />
          </svg>

          <!-- 暖色星尘：复用星尘的随机漂移数据，换成暖金小光点 -->
          <i
            v-for="dust in xmasDust"
            :key="`dust-${dust.id}`"
            class="atm-xmas-dust"
            :style="starStyle(dust)"
          ></i>

          <!-- 挂饰：铃铛（小叮当）/ 圣诞球 / 礼物盒 / 圣诞袜 / 拐杖糖 -->
          <span
            v-for="ornament in ornaments"
            :key="`orn-${ornament.id}`"
            class="atm-xmas-orn"
            :class="[`is-${ornament.kind}`, `is-${ornament.side}`, { 'is-far': ornament.far }]"
            :style="ornamentStyle(ornament)"
          >
            <i class="atm-xmas-orn-line"></i>
            <i class="atm-xmas-orn-body"></i>
          </span>

          <!-- 冬日场景：小屋 + 雪人堆 + 圣诞树 + 五角星 + 暖光，全部内联 SVG -->
          <svg
            class="atm-xmas-scene"
            viewBox="0 0 340 56"
            preserveAspectRatio="xMidYMax meet"
            aria-hidden="true"
          >
            <defs>
              <path
                id="xmas-star"
                d="M0-1 .235-.324.951-.309.38.124.588.809 0 .4-.588.809-.38.124-.951-.309-.235-.324Z"
              />
              <linearGradient id="xmas-ground" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0" stop-color="#ffffff" stop-opacity=".96" />
                <stop offset="1" stop-color="#dceefb" stop-opacity=".9" />
              </linearGradient>
              <radialGradient id="xmas-warm">
                <stop offset="0" stop-color="#ffd59a" stop-opacity=".7" />
                <stop offset="1" stop-color="#ffd59a" stop-opacity="0" />
              </radialGradient>
              <!-- 炊烟：中心亮、边缘带冰蓝灰并淡出，才能在浅色顶栏上看出体积 -->
              <radialGradient id="xmas-smoke">
                <stop offset="0" stop-color="#ffffff" stop-opacity=".96" />
                <stop offset="0.5" stop-color="#d3e4f7" stop-opacity=".9" />
                <stop offset="1" stop-color="#b9d2ee" stop-opacity="0" />
              </radialGradient>
              <!-- 左右渐隐：雪地两端溶进顶栏，不再出现硬边 -->
              <linearGradient id="xmas-edge-fade" x1="0" y1="0" x2="1" y2="0">
                <stop offset="0" stop-color="#000" />
                <stop offset="0.17" stop-color="#fff" />
                <stop offset="0.83" stop-color="#fff" />
                <stop offset="1" stop-color="#000" />
              </linearGradient>
              <mask id="xmas-edge">
                <rect x="-60" y="0" width="460" height="56" fill="url(#xmas-edge-fade)" />
              </mask>
            </defs>

            <g mask="url(#xmas-edge)">

            <!-- 暖光：小屋窗口与圣诞树顶各一团 -->
            <circle class="atm-xmas-glow" cx="158" cy="36" r="30" fill="url(#xmas-warm)" />
            <circle class="atm-xmas-glow is-late" cx="80" cy="18" r="20" fill="url(#xmas-warm)" />

            <!-- 五角星 -->
            <use class="atm-xmas-star s1" href="#xmas-star" transform="translate(22 13) scale(3.2)" />
            <use class="atm-xmas-star s2" href="#xmas-star" transform="translate(52 24) scale(2)" />
            <use class="atm-xmas-star s3" href="#xmas-star" transform="translate(116 10) scale(2.4)" />
            <use class="atm-xmas-star s4" href="#xmas-star" transform="translate(206 12) scale(2.8)" />
            <use class="atm-xmas-star s5" href="#xmas-star" transform="translate(244 22) scale(1.9)" />
            <use class="atm-xmas-star s6" href="#xmas-star" transform="translate(296 11) scale(2.4)" />

            <!-- 雪地：向两侧多铺一段，再由遮罩渐隐收尾 -->
            <path
              d="M-60 56V48C-20 45 40 42 110 44S196 41 250 45 360 43 400 46V56Z"
              fill="url(#xmas-ground)"
            />

            <!-- 圣诞树（薄荷绿三层 + 暖光灯串 + 树顶五角星） -->
            <g class="atm-xmas-tree">
              <rect x="78" y="46" width="4" height="7" rx="1" fill="#d9c7ae" />
              <path d="M80 22 94 48H66Z" fill="#cfeee2" stroke="#b3e0cf" stroke-width=".8" stroke-linejoin="round" />
              <path d="M80 14 90 34H70Z" fill="#daf3ea" stroke="#b3e0cf" stroke-width=".8" stroke-linejoin="round" />
              <path d="M80 7 87 22H73Z" fill="#e4f7f0" stroke="#b3e0cf" stroke-width=".8" stroke-linejoin="round" />
              <circle class="atm-xmas-bulb" cx="76" cy="40" r="1.3" />
              <circle class="atm-xmas-bulb is-late" cx="84" cy="36" r="1.3" />
              <circle class="atm-xmas-bulb" cx="79" cy="28" r="1.3" />
              <circle class="atm-xmas-bulb is-late" cx="83" cy="18" r="1.2" />
              <use class="atm-xmas-star is-top" href="#xmas-star" transform="translate(80 5) scale(3.6)" />
            </g>

            <!-- 小屋：烟囱炊烟 + 积雪屋顶 + 暖白墙 + 十字暖光窗 + 拱门花环 -->
            <g class="atm-xmas-cabin">
              <!-- 烟囱先画，底部压在屋顶积雪下面 -->
              <rect x="168.4" y="12" width="7.2" height="18" rx=".8" fill="#fff6e8" stroke="#d6e6f7" stroke-width=".8" />
              <rect x="167.2" y="10.8" width="9.6" height="2.6" rx=".9" fill="#fffaf0" stroke="#d6e6f7" stroke-width=".7" />
              <path d="M167 10.9c0-1.7 1.8-2.6 4.5-2.6s4.5.9 4.5 2.6Z" fill="#ffffff" stroke="#cfe3f7" stroke-width=".7" stroke-linejoin="round" />

              <!-- 炊烟：三缕淡蓝白烟依次上升、变大、淡出 -->
              <circle class="atm-xmas-smoke" cx="172" cy="6.6" r="2.8" />
              <circle class="atm-xmas-smoke is-2" cx="174" cy="5.8" r="2.2" />
              <circle class="atm-xmas-smoke is-3" cx="170.2" cy="5.2" r="1.9" />

              <!-- 山墙与墙体 -->
              <path d="M139 34 158 18.5 177 34Z" fill="#fffaf0" />
              <rect x="140" y="33" width="36" height="18" rx="1.2" fill="#fffaf0" stroke="#d6e6f7" stroke-width=".8" />

              <!-- 屋顶积雪：先描一圈淡蓝边，再压一层厚白，才有积雪的厚度 -->
              <path d="M135.5 33.4 158 15 180.5 33.4" fill="none" stroke="#cfe3f7" stroke-width="6.4" stroke-linecap="round" stroke-linejoin="round" />
              <path d="M135.5 33.4 158 15 180.5 33.4" fill="none" stroke="#ffffff" stroke-width="5" stroke-linecap="round" stroke-linejoin="round" />

              <!-- 阁楼圆窗 + 两扇十字窗：暖光玻璃，缓慢明暗 -->
              <circle class="atm-xmas-window" cx="158" cy="27.2" r="2.3" />
              <g class="atm-xmas-window">
                <rect x="144.6" y="36.6" width="9" height="8.4" rx="1.2" />
                <path d="M149.1 36.6v8.4M144.6 40.8h9" fill="none" stroke="#fff8e8" stroke-width=".7" />
              </g>
              <g class="atm-xmas-window is-late">
                <rect x="162.4" y="36.6" width="9" height="8.4" rx="1.2" />
                <path d="M166.9 36.6v8.4M162.4 40.8h9" fill="none" stroke="#fff8e8" stroke-width=".7" />
              </g>
              <!-- 窗台积雪 -->
              <path d="M143.8 45.5h10.6M161.6 45.5h10.6" stroke="#ffffff" stroke-width="1.4" stroke-linecap="round" />

              <!-- 拱门 + 花环 + 门把 -->
              <path d="M154.6 51V41.4a3.4 3.4 0 0 1 6.8 0V51Z" fill="#d5f1e6" stroke="#b3e0cf" stroke-width=".8" />
              <circle cx="158" cy="41.6" r="1.7" fill="none" stroke="#8fd3bd" stroke-width="1.1" />
              <circle cx="158" cy="39.9" r=".6" fill="#f5b26b" />
              <circle cx="159.9" cy="45.6" r=".55" fill="#f5c877" />

              <!-- 门口的暖光洒在雪地上 -->
              <ellipse cx="158" cy="51.6" rx="15" ry="2.2" fill="url(#xmas-warm)" opacity=".6" />
            </g>

            <!-- 雪人堆 -->
            <g class="atm-xmas-snowmen">
              <circle cx="206" cy="47" r="6" fill="#ffffff" stroke="#d3e5f8" stroke-width=".9" />
              <circle cx="206" cy="38.5" r="4.2" fill="#ffffff" stroke="#d3e5f8" stroke-width=".9" />
              <path d="M203 35.5h6l-1-3.6h-4Z" fill="#cfeee2" />
              <path d="M206 38.5l3.4.9-3.4.9Z" fill="#f5b26b" />

              <circle cx="221" cy="49" r="4.4" fill="#ffffff" stroke="#d3e5f8" stroke-width=".9" />
              <circle cx="221" cy="42.8" r="3" fill="#ffffff" stroke="#d3e5f8" stroke-width=".9" />
              <path d="M218.6 40.4h4.8l-.8-2.6h-3.2Z" fill="#dceefb" />
              <path d="M221 42.8l2.4.7-2.4.6Z" fill="#f5b26b" />

              <circle cx="233" cy="50.5" r="3.2" fill="#ffffff" stroke="#d3e5f8" stroke-width=".9" />
              <circle cx="233" cy="46" r="2.2" fill="#ffffff" stroke="#d3e5f8" stroke-width=".9" />
              <path d="M233 46l1.8.5-1.8.5Z" fill="#f5b26b" />
            </g>

            <!-- 远景小松树 -->
            <path d="M296 30 303 46H289Z" fill="#e2f6ef" stroke="#c6e9dc" stroke-width=".8" stroke-linejoin="round" />
            <path d="M296 23 301 35H291Z" fill="#e9f8f3" stroke="#c6e9dc" stroke-width=".8" stroke-linejoin="round" />
            </g>
          </svg>

          <span
            v-for="flake in xmasFlakes"
            :key="`xmas-${flake.id}`"
            class="atm-snow"
            :style="flakeStyle(flake)"
          >
            <i class="atm-snow-flake"></i>
          </span>

          <!-- 飘落彩带：复用雪花的下落数据，换成小丝带片 -->
          <span
            v-for="piece in xmasConfetti"
            :key="`confetti-${piece.id}`"
            class="atm-snow atm-xmas-confetti"
            :class="`is-c${piece.id % 4}`"
            :style="flakeStyle(piece)"
          >
            <i class="atm-xmas-confetti-piece"></i>
          </span>
        </div>

        <div v-else-if="current === 'ambient'" key="ambient" class="atm-layer">
          <i
            v-for="shape in shapes"
            :key="`shape-${shape.id}`"
            class="atm-shape"
            :class="`is-${shape.kind}`"
            :style="shapeStyle(shape)"
            @animationiteration="respawnShape(shape.id)"
          ></i>
        </div>

        <div v-else-if="current === 'stars'" key="stars" class="atm-layer">
          <i
            v-for="star in stars"
            :key="star.id"
            class="atm-dot"
            :style="starStyle(star)"
          ></i>
          <i
            v-for="sparkle in sparkles"
            :key="`sparkle-${sparkle.id}`"
            class="atm-sparkle"
            :style="sparkleStyle(sparkle)"
          ></i>
          <span
            v-if="SHOW_METEOR"
            class="atm-meteor"
            :style="meteorStyle(meteor)"
            @animationiteration="rollMeteor"
          >
            <i class="atm-meteor-tail"></i>
            <i class="atm-meteor-head"></i>
          </span>
          <!-- 切进「星尘」时立即划过一颗，不等低频循环 -->
          <span class="atm-meteor atm-meteor-intro" :style="meteorStyle(meteor)">
            <i class="atm-meteor-tail"></i>
            <i class="atm-meteor-head"></i>
          </span>
        </div>
      </Transition>
    </div>

    <!-- 底边流光只属于极光主题：切进来先立刻扫一次，之后按周期循环 -->
    <template v-if="current === 'aurora'">
      <i class="atm-sweep atm-sweep-intro"></i>
      <i class="atm-sweep"></i>
    </template>
  </div>
</template>

<style scoped>
.topbar-atmosphere {
  position: absolute;
  inset: 0;
  z-index: -1;
  overflow: hidden;
  pointer-events: none;
  /* 浅色主题下的雪花/雨丝配色；深色主题覆盖色值变量即可 */
  --flake: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cdefs%3E%3Cg id='a'%3E%3Cpath d='M12 3.2V12'/%3E%3Cpath d='M12 6.9l-1.7-1.7M12 6.9l1.7-1.7'/%3E%3C/g%3E%3C/defs%3E%3Cg fill='none' stroke-linecap='round' stroke='%234f76bd' stroke-opacity='.62' stroke-width='4'%3E%3Cuse href='%23a'/%3E%3Cuse href='%23a' transform='rotate(60 12 12)'/%3E%3Cuse href='%23a' transform='rotate(120 12 12)'/%3E%3Cuse href='%23a' transform='rotate(180 12 12)'/%3E%3Cuse href='%23a' transform='rotate(240 12 12)'/%3E%3Cuse href='%23a' transform='rotate(300 12 12)'/%3E%3C/g%3E%3Cg fill='none' stroke-linecap='round' stroke='%23fff' stroke-width='1.4'%3E%3Cuse href='%23a'/%3E%3Cuse href='%23a' transform='rotate(60 12 12)'/%3E%3Cuse href='%23a' transform='rotate(120 12 12)'/%3E%3Cuse href='%23a' transform='rotate(180 12 12)'/%3E%3Cuse href='%23a' transform='rotate(240 12 12)'/%3E%3Cuse href='%23a' transform='rotate(300 12 12)'/%3E%3C/g%3E%3C/svg%3E");
  --brand-rgb: 53, 109, 243;
  --ink-rgb: 43, 88, 200;
  --sparkle: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cpath d='M12 1.8Q13.2 9.6 22.2 12Q13.2 14.4 12 22.2Q10.8 14.4 1.8 12Q10.8 9.6 12 1.8Z' fill='%235d84c9' fill-opacity='.9'/%3E%3C/svg%3E");
  /* 氛围形粒子：圆环 / 实心五角星 / 空心五角星 */
  --ring: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Ccircle cx='12' cy='12' r='8' fill='none' stroke='%235d84c9' stroke-opacity='.95' stroke-width='1.7'/%3E%3C/svg%3E");
  --star-solid: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cpath d='M12 3L14.23 8.93L20.56 9.22L15.61 13.17L17.29 19.28L12 15.8L6.71 19.28L8.39 13.17L3.44 9.22L9.77 8.93Z' fill='%235d84c9' fill-opacity='.95'/%3E%3C/svg%3E");
  --star-line: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cpath d='M12 3L14.23 8.93L20.56 9.22L15.61 13.17L17.29 19.28L12 15.8L6.71 19.28L8.39 13.17L3.44 9.22L9.77 8.93Z' fill='none' stroke='%235d84c9' stroke-opacity='.95' stroke-width='1.6' stroke-linejoin='round'/%3E%3C/svg%3E");
  /* 空心爱心 / 十字光点 */
  --heart: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cpath d='M19 14c1.49-1.46 3-3.21 3-5.5A5.5 5.5 0 0 0 16.5 3c-1.76 0-3 .5-4.5 2-1.5-1.5-2.74-2-4.5-2A5.5 5.5 0 0 0 2 8.5c0 2.3 1.5 4.05 3 5.5l7 7Z' fill='none' stroke='%235d84c9' stroke-opacity='.95' stroke-width='1.5' stroke-linejoin='round' stroke-linecap='round'/%3E%3C/svg%3E");
  --cross: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cpath d='M10.9 2h2.2v8.9H22v2.2h-8.9V22h-2.2v-8.9H2v-2.2h8.9z' fill='%235d84c9' fill-opacity='.92'/%3E%3C/svg%3E");
  /* 圣诞挂饰：铃铛（小叮当）/ 圣诞球 / 礼物盒 / 圣诞袜 / 拐杖糖 */
  --orn-bell: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cpath d='M12 3.4c-3.5 0-5.6 2.6-5.6 6.1 0 3.2-1 4.7-2.3 5.8h15.8c-1.3-1.1-2.3-2.6-2.3-5.8 0-3.5-2.1-6.1-5.6-6.1z' fill='%23ffd98f' stroke='%23eeb866' stroke-width='.9' stroke-linejoin='round'/%3E%3Ccircle cx='12' cy='18' r='1.9' fill='%23f3b85a'/%3E%3Cpath d='M12 3.4V1.8' stroke='%23eeb866' stroke-width='1' stroke-linecap='round'/%3E%3Cpath d='M8.8 6.4c.8-1.2 1.8-1.9 3-2.1' fill='none' stroke='%23fff8e6' stroke-width='1' stroke-linecap='round'/%3E%3C/svg%3E");
  --orn-ball: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Ccircle cx='12' cy='14' r='7.4' fill='%23cfe6fb' stroke='%23a4cbee' stroke-width='.9'/%3E%3Cpath d='M5 12.4h14M5.4 16.6h13.2' stroke='%23ffffff' stroke-width='1.1' stroke-linecap='round' opacity='.85'/%3E%3Crect x='10' y='4.2' width='4' height='2.8' rx='.8' fill='%23ffd98f' stroke='%23eeb866' stroke-width='.6'/%3E%3Cpath d='M8.6 10.4c.9-1.5 2.2-2.4 3.8-2.8' fill='none' stroke='%23ffffff' stroke-width='1.1' stroke-linecap='round'/%3E%3C/svg%3E");
  --orn-gift: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Crect x='4.6' y='10.4' width='14.8' height='10.2' rx='1.4' fill='%23d5f1e6' stroke='%23a6dac7' stroke-width='.9'/%3E%3Crect x='3.6' y='7.2' width='16.8' height='4' rx='1.2' fill='%23e8f8f1' stroke='%23a6dac7' stroke-width='.9'/%3E%3Crect x='10.6' y='7.2' width='2.8' height='13.4' fill='%23ffd591'/%3E%3Cpath d='M12 7.2c-1.5-3-5-3.3-4.5-.8.4 1.7 2.7 1.3 4.5.8zm0 0c1.5-3 5-3.3 4.5-.8-.4 1.7-2.7 1.3-4.5.8z' fill='%23ffd591' stroke='%23eeb866' stroke-width='.6' stroke-linejoin='round'/%3E%3C/svg%3E");
  --orn-sock: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cpath d='M8.2 4h6.8v9c0 1 .5 1.7 1.4 2.1l2.4 1.1c2.1 1 2.6 3.7.3 4.7-1.7.8-4.5.8-6.5.1-3-.9-4.9-3.2-4.9-6.3z' fill='%23fffaf0' stroke='%23d3e5f8' stroke-width='.9' stroke-linejoin='round'/%3E%3Crect x='7.2' y='2.8' width='8.8' height='3.6' rx='1.3' fill='%23cfeee2' stroke='%23a6dac7' stroke-width='.8'/%3E%3Cpath d='M8.2 12.8h6.8' stroke='%23ffd591' stroke-width='1.3' stroke-linecap='round'/%3E%3C/svg%3E");
  --orn-candy: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cpath d='M9.2 21V8.6a3.9 3.9 0 0 1 7.8 0v1.6' fill='none' stroke='%23e3effb' stroke-width='3.4' stroke-linecap='round'/%3E%3Cpath d='M9.2 21V8.6a3.9 3.9 0 0 1 7.8 0v1.6' fill='none' stroke='%238fbfee' stroke-width='3.4' stroke-dasharray='2 3.4'/%3E%3C/svg%3E");
  /* 飘落彩带片：冰蓝 / 薄荷 / 暖金 / 暖白四种配色 */
  --confetti-1: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cpath d='M3 12c3.5-5 7 5 10.5 0s4.5-3 7.5 0' fill='none' stroke='%239cc6ee' stroke-width='2.6' stroke-linecap='round'/%3E%3C/svg%3E");
  --confetti-2: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cpath d='M3 12c3.5-5 7 5 10.5 0s4.5-3 7.5 0' fill='none' stroke='%238fd9c1' stroke-width='2.6' stroke-linecap='round'/%3E%3C/svg%3E");
  --confetti-3: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cpath d='M3 12c3.5-5 7 5 10.5 0s4.5-3 7.5 0' fill='none' stroke='%23f5c877' stroke-width='2.6' stroke-linecap='round'/%3E%3C/svg%3E");
  --confetti-4: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cpath d='M3 12c3.5-5 7 5 10.5 0s4.5-3 7.5 0' fill='none' stroke='%23ffdca8' stroke-width='2.6' stroke-linecap='round'/%3E%3C/svg%3E");
  /* 圣诞主题雪花：同一套六角雪花造型，外圈换成淡冰蓝、芯线换成暖白 */
  --flake-xmas: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cdefs%3E%3Cg id='a'%3E%3Cpath d='M12 3.2V12'/%3E%3Cpath d='M12 6.9l-1.7-1.7M12 6.9l1.7-1.7'/%3E%3C/g%3E%3C/defs%3E%3Cg fill='none' stroke-linecap='round' stroke='%237fb2e5' stroke-opacity='.6' stroke-width='4'%3E%3Cuse href='%23a'/%3E%3Cuse href='%23a' transform='rotate(60 12 12)'/%3E%3Cuse href='%23a' transform='rotate(120 12 12)'/%3E%3Cuse href='%23a' transform='rotate(180 12 12)'/%3E%3Cuse href='%23a' transform='rotate(240 12 12)'/%3E%3Cuse href='%23a' transform='rotate(300 12 12)'/%3E%3C/g%3E%3Cg fill='none' stroke-linecap='round' stroke='%23fffaf0' stroke-width='1.5'%3E%3Cuse href='%23a'/%3E%3Cuse href='%23a' transform='rotate(60 12 12)'/%3E%3Cuse href='%23a' transform='rotate(120 12 12)'/%3E%3Cuse href='%23a' transform='rotate(180 12 12)'/%3E%3Cuse href='%23a' transform='rotate(240 12 12)'/%3E%3Cuse href='%23a' transform='rotate(300 12 12)'/%3E%3C/g%3E%3C/svg%3E");
}

/* 粒子层单独做右侧渐隐遮罩，底边的流光不受影响 */
.atm-field {
  position: absolute;
  inset: 0;
  overflow: hidden;
  -webkit-mask-image: linear-gradient(100deg, #000 0%, #000 44%, transparent 78%);
  mask-image: linear-gradient(100deg, #000 0%, #000 44%, transparent 78%);
}

/* 极光两边都收淡、只在顶栏中部有存在感，避免和白色侧栏、右侧操作区之间出现硬边 */
.is-aurora .atm-field {
  -webkit-mask-image: linear-gradient(90deg, transparent 0%, #000 16%, #000 58%, transparent 92%);
  mask-image: linear-gradient(90deg, transparent 0%, #000 16%, #000 58%, transparent 92%);
}

/* 底边发丝线上的流光：约 6s 一轮，后段掠过头部 */
.atm-sweep {
  position: absolute;
  left: 0;
  bottom: 0;
  width: 220px;
  height: 1px;
  background: linear-gradient(
    90deg,
    transparent,
    rgba(var(--brand-rgb), 0.7) 50%,
    transparent
  );
  opacity: 0;
  animation: atm-sweep 6s ease-in-out infinite;
  will-change: transform, opacity;
}

@keyframes atm-sweep {
  0%,
  52% {
    transform: translate3d(-220px, 0, 0);
    opacity: 0;
  }

  60% {
    opacity: 1;
  }

  90% {
    opacity: 0.55;
  }

  100% {
    transform: translate3d(100vw, 0, 0);
    opacity: 0;
  }
}

/* 切进「极光」时的第一次流光：不等 6s 周期，立刻从左扫到右 */
.atm-sweep-intro {
  animation: atm-sweep-intro 1.7s ease-out 1 both;
}

@keyframes atm-sweep-intro {
  0% {
    transform: translate3d(-220px, 0, 0);
    opacity: 0;
  }

  14% {
    opacity: 1;
  }

  80% {
    opacity: 0.75;
  }

  100% {
    transform: translate3d(100vw, 0, 0);
    opacity: 0;
  }
}

/* ——— 极光：两条冷色光带整体缓慢横移，上下也收淡 ———
   之前只动 background-position，色带内又是大片近似平色，移动时像素几乎没变化，
   所以“看不出在动”；改成整体 transform 平移 + 更明显的明暗起伏才有动感。 */
.atm-aurora-band {
  position: absolute;
  inset: -20% -12%;
  background-repeat: no-repeat;
  background-size: 100% 100%;
  /* 只在顶栏上半部有颜色，往下淡出，不会和下方标签栏形成色带断层 */
  -webkit-mask-image: linear-gradient(180deg, #000 0%, #000 30%, transparent 88%);
  mask-image: linear-gradient(180deg, #000 0%, #000 30%, transparent 88%);
  animation: atm-aurora-drift 13s ease-in-out infinite alternate;
  will-change: transform, opacity;
}

.atm-aurora-band.b1 {
  background-image: linear-gradient(
    100deg,
    transparent 4%,
    rgba(94, 196, 255, 0.22) 24%,
    rgba(124, 140, 255, 0.08) 46%,
    rgba(92, 200, 255, 0.18) 64%,
    transparent 96%
  );
}

.atm-aurora-band.b2 {
  background-image: linear-gradient(
    80deg,
    transparent 3%,
    rgba(120, 225, 220, 0.16) 30%,
    rgba(140, 160, 255, 0.07) 52%,
    rgba(120, 200, 255, 0.14) 70%,
    transparent 97%
  );
  animation-duration: 18s;
  animation-delay: -12s;
  animation-direction: alternate-reverse;
}

/* 整体平移 + 明暗呼吸，平移量按光带自身宽度算，约顶栏宽度的 ±9% */
@keyframes atm-aurora-drift {
  0% {
    transform: translate3d(-7%, 0, 0);
    opacity: 0.55;
  }

  45% {
    opacity: 1;
  }

  100% {
    transform: translate3d(7%, 0, 0);
    opacity: 0.75;
  }
}

/* ——— 圣诞：沿用极光的两条光带与漂移动画，只把色系换成淡冰蓝 / 暖白 / 极浅薄荷绿 ——— */
.is-christmas .atm-field {
  -webkit-mask-image: linear-gradient(90deg, transparent 0%, #000 8%, #000 80%, transparent 95%);
  mask-image: linear-gradient(90deg, transparent 0%, #000 8%, #000 80%, transparent 95%);
}

.atm-xmas-band.b1 {
  background-image: linear-gradient(
    100deg,
    transparent 4%,
    rgba(170, 214, 252, 0.3) 24%,
    rgba(255, 245, 228, 0.42) 48%,
    rgba(176, 236, 216, 0.26) 68%,
    transparent 96%
  );
}

.atm-xmas-band.b2 {
  background-image: linear-gradient(
    80deg,
    transparent 3%,
    rgba(184, 240, 222, 0.24) 28%,
    rgba(255, 248, 236, 0.36) 52%,
    rgba(182, 220, 252, 0.22) 72%,
    transparent 97%
  );
  animation-duration: 18s;
  animation-delay: -12s;
  animation-direction: alternate-reverse;
}

/* 场景整体坐在顶栏底部居中偏左，避开右侧操作区；宽度固定，窄屏按比例缩 */
.atm-xmas-scene {
  position: absolute;
  left: 50%;
  bottom: 0;
  width: 340px;
  height: 56px;
  max-width: 100%;
  transform: translateX(-56%);
  overflow: visible;
}

/* 暖光呼吸：窗口与树顶两团光错开节奏 */
.atm-xmas-glow {
  opacity: 0.75;
  animation: atm-xmas-glow 5.2s ease-in-out infinite alternate;
}

.atm-xmas-glow.is-late {
  animation-delay: -2.6s;
}

@keyframes atm-xmas-glow {
  from {
    opacity: 0.5;
  }

  to {
    opacity: 0.9;
  }
}

/* 五角星：暖白填充 + 极淡金边，各自错峰闪烁（只动 opacity，位置交给 SVG 的 transform） */
.atm-xmas-star {
  fill: #fff3d6;
  stroke: #f3c27a;
  stroke-width: 0.12;
  animation: atm-xmas-star 3.6s ease-in-out infinite alternate;
}

.atm-xmas-star.is-top {
  fill: #ffe3a6;
  stroke: #f0b85f;
  animation-duration: 2.8s;
}

.atm-xmas-star.s2,
.atm-xmas-star.s5 {
  animation-delay: -1.1s;
}

.atm-xmas-star.s3,
.atm-xmas-star.s6 {
  animation-delay: -2.2s;
}

.atm-xmas-star.s4 {
  animation-delay: -2.9s;
}

@keyframes atm-xmas-star {
  from {
    opacity: 0.5;
  }

  to {
    opacity: 1;
  }
}

/* 树上的暖色小灯串 */
.atm-xmas-bulb {
  fill: #ffd08a;
  animation: atm-xmas-bulb 2.4s ease-in-out infinite alternate;
}

.atm-xmas-bulb.is-late {
  fill: #ffe9c2;
  animation-delay: -1.2s;
}

@keyframes atm-xmas-bulb {
  from {
    opacity: 0.45;
  }

  to {
    opacity: 1;
  }
}

/* 小屋窗口：暖光玻璃，缓慢明暗 */
.atm-xmas-window {
  fill: #ffd89a;
  stroke: #f0c48a;
  stroke-width: 0.7;
  animation: atm-xmas-glow 4.4s ease-in-out infinite alternate;
}

.atm-xmas-window.is-late {
  animation-delay: -2.2s;
}

/* 炊烟：三缕淡蓝白烟依次上升、变大、淡出，略微被风吹向左侧 */
.atm-xmas-smoke {
  fill: url(#xmas-smoke);
  opacity: 0;
  transform-box: fill-box;
  transform-origin: center;
  animation: atm-xmas-smoke 5.6s ease-out infinite;
}

.atm-xmas-smoke.is-2 {
  animation-delay: -1.9s;
}

.atm-xmas-smoke.is-3 {
  animation-delay: -3.7s;
}

@keyframes atm-xmas-smoke {
  0% {
    opacity: 0;
    transform: translate3d(0, 3px, 0) scale(0.55);
  }

  22% {
    opacity: 1;
  }

  100% {
    opacity: 0;
    transform: translate3d(-5px, -9px, 0) scale(1.7);
  }
}

/* 圣诞主题的雪花：沿用同一套下落/摆动动画，只换配色（淡冰蓝描边 + 暖白芯） */
.is-christmas .atm-snow-flake {
  background-image: var(--flake-xmas);
}

/* ——— 圣诞飘带：两条波浪丝带横贯顶栏上沿，缓慢左右游走 ——— */
.atm-xmas-ribbon {
  position: absolute;
  top: 0;
  left: -6%;
  width: 112%;
  height: 18px;
  opacity: 0.72;
  animation: atm-xmas-ribbon 17s ease-in-out infinite alternate;
  will-change: transform;
}

@keyframes atm-xmas-ribbon {
  from {
    transform: translate3d(-2%, 0, 0);
  }

  to {
    transform: translate3d(2%, 0, 0);
  }
}

/* ——— 暖色星尘：沿用星尘的闪烁/漂移动画，光点换成暖金 ——— */
.atm-xmas-dust {
  position: absolute;
  top: var(--top, 0);
  left: var(--left, 0);
  width: var(--size, 2px);
  height: var(--size, 2px);
  border-radius: 50%;
  background: rgba(255, 214, 150, 0.95);
  box-shadow: 0 0 6px 1px rgba(255, 196, 120, 0.5);
  opacity: 0.5;
  animation:
    atm-dot-twinkle var(--tw, 4s) ease-in-out infinite,
    atm-dot-drift var(--dr, 26s) ease-in-out infinite;
  animation-delay: var(--tw-delay, 0s), var(--dr-delay, 0s);
  will-change: transform, opacity;
}

/* ——— 圣诞挂饰：细线从顶栏上沿垂下，整体绕顶端缓慢摆动 ——— */
.atm-xmas-orn {
  position: absolute;
  top: 0;
  width: var(--size, 13px);
  transform-origin: 50% 0;
  animation: atm-xmas-swing var(--sway-dur, 4s) ease-in-out infinite alternate;
  animation-delay: var(--sway-delay, 0s);
  will-change: transform;
}

/* 以中线为基准向两侧排开，中间留给小屋场景 */
.atm-xmas-orn.is-left {
  right: calc(50% + var(--off, 300px));
}

.atm-xmas-orn.is-right {
  left: calc(50% + var(--off, 400px));
}

.atm-xmas-orn-line {
  display: block;
  width: 1px;
  height: var(--drop, 10px);
  margin: 0 auto;
  background: linear-gradient(180deg, rgba(168, 200, 236, 0.12), rgba(168, 200, 236, 0.72));
}

.atm-xmas-orn-body {
  display: block;
  width: var(--size, 13px);
  height: var(--size, 13px);
  background: center / contain no-repeat;
}

.atm-xmas-orn.is-bell .atm-xmas-orn-body {
  background-image: var(--orn-bell);
}

.atm-xmas-orn.is-ball .atm-xmas-orn-body {
  background-image: var(--orn-ball);
}

.atm-xmas-orn.is-gift .atm-xmas-orn-body {
  background-image: var(--orn-gift);
}

.atm-xmas-orn.is-sock .atm-xmas-orn-body {
  background-image: var(--orn-sock);
}

.atm-xmas-orn.is-candy .atm-xmas-orn-body {
  background-image: var(--orn-candy);
}

@keyframes atm-xmas-swing {
  from {
    transform: rotate(-5deg);
  }

  to {
    transform: rotate(5deg);
  }
}

/* ——— 飘落彩带：沿用雪花的下落/摆动/自转，形状换成小丝带片，四种配色轮换 ——— */
.atm-xmas-confetti-piece {
  display: block;
  width: 74%;
  height: 74%;
  margin: 13%;
  background: var(--confetti-1) center / contain no-repeat;
  animation:
    atm-snow-sway var(--sway-dur, 4.5s) ease-in-out infinite alternate,
    atm-snow-spin var(--spin-dur, 12s) linear infinite;
  animation-delay: var(--sway-delay, 0s), var(--spin-delay, 0s);
}

.atm-xmas-confetti.is-c1 .atm-xmas-confetti-piece {
  background-image: var(--confetti-2);
}

.atm-xmas-confetti.is-c2 .atm-xmas-confetti-piece {
  background-image: var(--confetti-3);
}

.atm-xmas-confetti.is-c3 .atm-xmas-confetti-piece {
  background-image: var(--confetti-4);
}

/* 窄屏：离中线最远的两串挂饰放不下，直接隐藏 */
@media (max-width: 1180px) {
  .atm-xmas-orn.is-far {
    display: none;
  }
}

.atm-layer {
  position: absolute;
  inset: 0;
}

.atm-particle {
  position: absolute;
  top: var(--top, 0);
  left: var(--left, 0);
  display: block;
  opacity: 0;
  animation-delay: var(--delay, 0s);
  animation-duration: var(--dur, 10s);
  animation-timing-function: linear;
  animation-iteration-count: infinite;
  will-change: transform;
}

/* ——— 雪花：外层负责匀速下落，内层负责左右摆动和自转 ———
   摆动的横向坐标如果和下落写在同一个关键帧里，只能做折线，看起来一顿一顿的；
   拆成两层后，摆动用 alternate + ease-in-out 往复，才是连续的飘。 */
.atm-snow {
  position: absolute;
  top: var(--top, 0);
  left: var(--left, 0);
  width: var(--size, 12px);
  height: var(--size, 12px);
  opacity: 0;
  animation: atm-snow-fall var(--dur, 14s) linear infinite;
  animation-delay: var(--delay, 0s);
  will-change: transform, opacity;
}

@keyframes atm-snow-fall {
  0% {
    transform: translate3d(0, -70px, 0);
    opacity: 0;
  }

  8%,
  88% {
    opacity: var(--op, 0.6);
  }

  100% {
    transform: translate3d(0, 70px, 0);
    opacity: 0;
  }
}

.atm-snow-flake {
  display: block;
  width: 100%;
  height: 100%;
  background: var(--flake) center / contain no-repeat;
  animation:
    atm-snow-sway var(--sway-dur, 4.5s) ease-in-out infinite alternate,
    atm-snow-spin var(--spin-dur, 12s) linear infinite;
  animation-delay: var(--sway-delay, 0s), var(--spin-delay, 0s);
}

/* 两端自动缓入缓出，像被风慢慢推着换方向，而不是在中间折返 */
@keyframes atm-snow-sway {
  from {
    transform: translate3d(calc(var(--sway, 16px) * -1), 0, 0);
  }

  to {
    transform: translate3d(var(--sway, 16px), 0, 0);
  }
}

/* 自身缓慢自转，用独立的 rotate 属性，和横向摆动互不覆盖 */
@keyframes atm-snow-spin {
  from {
    rotate: var(--r0, 0deg);
  }

  to {
    rotate: calc(var(--r0, 0deg) + 360deg);
  }
}

/* ——— 细雨：细长半透明雨丝，斜向匀速下落 ——— */
.atm-drop {
  width: var(--w, 2px);
  height: var(--len, 12px);
  /* 用椭圆径向渐变代替实心条：四边都收淡，落下时是柔和雨丝而不是硬线条 */
  background: radial-gradient(
    50% 50% at 50% 50%,
    rgba(var(--brand-rgb), 0.95) 0%,
    rgba(var(--brand-rgb), 0.55) 42%,
    rgba(var(--brand-rgb), 0) 100%
  );
  animation-name: atm-drop-fall;
}

@keyframes atm-drop-fall {
  0% {
    transform: translate3d(0, -30px, 0) rotate(var(--tilt, 10deg));
    opacity: 0;
  }

  12%,
  88% {
    opacity: var(--op, 0.3);
  }

  100% {
    transform: translate3d(var(--drift, -20px), 90px, 0) rotate(var(--tilt, 10deg));
    opacity: 0;
  }
}

/* ——— 氛围形粒子：圆环、实心星、空心星，比星点大而淡，慢飘慢转 ——— */
.atm-shape {
  position: absolute;
  top: var(--top, 0);
  left: var(--left, 0);
  width: var(--size, 10px);
  height: var(--size, 10px);
  background-repeat: no-repeat;
  background-position: center;
  background-size: contain;
  opacity: 0;
  rotate: var(--r0, 0deg);
  animation: atm-shape-life var(--dr, 18s) ease-in-out infinite;
  animation-delay: var(--dr-delay, 0s);
  will-change: transform, opacity;
}

.atm-shape.is-ring {
  background-image: var(--ring);
}

.atm-shape.is-star {
  background-image: var(--star-solid);
}

.atm-shape.is-starline {
  background-image: var(--star-line);
}

.atm-shape.is-heart {
  background-image: var(--heart);
}

.atm-shape.is-cross {
  background-image: var(--cross);
}

/* 一次“生命”：淡入 → 漂移两个随机落点 → 淡出；结束时由 JS 换到新位置 */
@keyframes atm-shape-life {
  0% {
    transform: translate3d(0, 0, 0);
    rotate: var(--r0, 0deg);
    scale: 0.86;
    opacity: 0;
  }

  14% {
    opacity: var(--op, 0.6);
  }

  33% {
    transform: translate3d(var(--dx1, 4px), var(--dy1, -3px), 0);
  }

  55% {
    scale: 1.08;
    opacity: calc(var(--op, 0.6) * 0.65);
  }

  70% {
    transform: translate3d(var(--dx2, -3px), var(--dy2, 3px), 0);
  }

  86% {
    opacity: var(--op, 0.6);
  }

  100% {
    transform: translate3d(0, 0, 0);
    rotate: calc(var(--r0, 0deg) + var(--spin, 0deg));
    scale: 0.9;
    opacity: 0;
  }
}

/* ——— 星尘：光点各自独立随机漂移 + 自己的明暗节奏，不再整层一起左右摆 ——— */
.atm-dot {
  position: absolute;
  top: var(--top, 0);
  left: var(--left, 0);
  width: var(--size, 2px);
  height: var(--size, 2px);
  border-radius: 50%;
  background: rgba(var(--ink-rgb), 0.95);
  box-shadow: 0 0 5px 0.5px rgba(var(--brand-rgb), 0.42);
  opacity: 0.5;
  animation:
    atm-dot-twinkle var(--tw, 4s) ease-in-out infinite,
    atm-dot-drift var(--dr, 26s) ease-in-out infinite;
  animation-delay: var(--tw-delay, 0s), var(--dr-delay, 0s);
  will-change: transform, opacity;
}

@keyframes atm-dot-twinkle {
  0%,
  100% {
    opacity: 0.2;
    scale: 0.82;
  }

  50% {
    opacity: var(--op, 0.9);
    scale: 1.14;
  }
}

/* 两个随机落点组成的漂移路径：每颗星星幅度、方向、时长都不同 */
@keyframes atm-dot-drift {
  0%,
  100% {
    transform: translate3d(0, 0, 0);
  }

  32% {
    transform: translate3d(var(--dx1, 3px), var(--dy1, -2px), 0);
  }

  68% {
    transform: translate3d(var(--dx2, -4px), var(--dy2, 3px), 0);
  }
}

/* 星光：在星点之间点几颗真正的星星，位置/大小/节奏随机，错峰亮起、轻微转动 */
.atm-sparkle {
  position: absolute;
  top: var(--top, 20%);
  left: var(--left, 10%);
  width: var(--size, 9px);
  height: var(--size, 9px);
  background: var(--sparkle) center / contain no-repeat;
  opacity: 0.5;
  animation: atm-sparkle var(--dur, 5s) ease-in-out infinite;
  animation-delay: var(--delay, 0s);
}

@keyframes atm-sparkle {
  0%,
  100% {
    opacity: 0.22;
    transform: rotate(-10deg) scale(0.8);
  }

  50% {
    opacity: 0.95;
    transform: rotate(10deg) scale(1.12);
  }
}

/* 流星：头部光点带着身后的尾迹飞，尾迹在飞行中拉伸/收回，不是整条线平移 */
.atm-meteor {
  position: absolute;
  top: var(--top, 18%);
  left: var(--left, 10%);
  width: 0;
  height: 0;
  opacity: 0;
  transform-origin: 0 0;
  animation: atm-meteor-fly var(--dur, 9s) linear infinite;
  animation-delay: var(--delay, 0s);
  will-change: transform, opacity;
}

.atm-meteor-tail {
  position: absolute;
  right: 0;
  top: -1px;
  width: var(--len, 84px);
  height: 2px;
  border-radius: 999px;
  background: linear-gradient(
    90deg,
    transparent,
    rgba(var(--brand-rgb), 0.18) 24%,
    rgba(var(--brand-rgb), 0.62) 70%,
    rgba(var(--brand-rgb), 1) 97%,
    transparent 100%
  );
  transform-origin: 100% 50%;
  animation: atm-meteor-tail var(--dur, 9s) ease-out infinite;
  animation-delay: var(--delay, 0s);
}

/* 尾迹从短到长再回收，配合头部飞行才有“划过”的感觉 */
@keyframes atm-meteor-tail {
  0%,
  86% {
    transform: scaleX(0.35);
    opacity: 0.7;
  }

  93% {
    transform: scaleX(1);
    opacity: 1;
  }

  100% {
    transform: scaleX(0.72);
    opacity: 0.4;
  }
}

.atm-meteor-head {
  position: absolute;
  left: -1.5px;
  top: -1.5px;
  width: 3px;
  height: 3px;
  border-radius: 50%;
  background: rgb(var(--brand-rgb));
  box-shadow: 0 0 6px 1px rgba(var(--brand-rgb), 0.55);
}

@keyframes atm-meteor-fly {
  0%,
  86% {
    opacity: 0;
    transform: translate3d(0, 0, 0) rotate(var(--tilt, 12deg));
  }

  88% {
    opacity: 0;
  }

  92% {
    opacity: 1;
  }

  96% {
    opacity: 0.85;
  }

  100% {
    opacity: 0;
    transform: translate3d(var(--dx, 170px), var(--dy, 40px), 0) rotate(var(--tilt, 12deg));
  }
}

/* 切进星尘时的一次性流星：1.3s 内直接划过，不进入低频循环 */
.atm-meteor-intro {
  animation: atm-meteor-fly-once 1.3s ease-out 1 both;
}

.atm-meteor-intro .atm-meteor-tail {
  animation: atm-meteor-tail-once 1.3s ease-out 1 both;
}

@keyframes atm-meteor-fly-once {
  0% {
    opacity: 0;
    transform: translate3d(0, 0, 0) rotate(var(--tilt, 12deg));
  }

  8% {
    opacity: 1;
  }

  88% {
    opacity: 0.9;
  }

  100% {
    opacity: 0;
    transform: translate3d(var(--dx, 170px), var(--dy, 40px), 0) rotate(var(--tilt, 12deg));
  }
}

@keyframes atm-meteor-tail-once {
  0% {
    transform: scaleX(0.45);
    opacity: 0.5;
  }

  35% {
    transform: scaleX(1);
    opacity: 1;
  }

  100% {
    transform: scaleX(0.9);
    opacity: 0.5;
  }
}

/* 主题切换：先淡出旧层再淡入新层 */
.atm-fade-enter-active,
.atm-fade-leave-active {
  transition: opacity 0.26s ease;
}

.atm-fade-enter-from,
.atm-fade-leave-to {
  opacity: 0;
}

/* 深色主题（若外层加了 .dark）：星点与雨丝换成浅蓝，雪花本身的白色描边两边都适配 */
:global(.dark) .topbar-atmosphere {
  --ink-rgb: 176, 198, 255;
  --brand-rgb: 150, 182, 255;
}

/* 降低动态偏好：粒子直接不渲染，星点保留静态微光 */
@media (prefers-reduced-motion: reduce) {
  .atm-particle,
  .atm-snow,
  .atm-meteor,
  .atm-sweep {
    display: none;
  }

  .atm-aurora-band {
    animation: none;
  }

  .atm-dot,
  .atm-sparkle,
  .atm-shape {
    animation: none;
  }

  .atm-xmas-glow,
  .atm-xmas-star,
  .atm-xmas-bulb,
  .atm-xmas-window,
  .atm-xmas-dust,
  .atm-xmas-orn,
  .atm-xmas-ribbon {
    animation: none;
  }

  /* 炊烟在静态下保留淡淡一缕 */
  .atm-xmas-smoke {
    animation: none;
    opacity: 0.8;
  }

  .atm-dot {
    opacity: 0.5;
  }

  .atm-sparkle {
    opacity: 0.45;
  }

  .atm-shape {
    opacity: 0.32;
  }
}
</style>
