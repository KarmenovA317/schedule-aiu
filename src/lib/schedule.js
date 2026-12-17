import { addDays, toMin } from './time.js'
import { getLang, tr } from './i18n.js'

export const APP_TITLE = 'Schedule AIU'
export const GROUPS = ['EIT26-1', 'EIT26-2', 'EIT26-3', 'EIT26-4', 'BI26-1']
export const DEFAULT_GROUP = 'EIT26-4'

export const SUBJECTS = ['EE', 'STEM', 'COMB', 'HIS', 'KAZ', 'DEU']
// small tag next to the subject name when it differs from the code (Combinatorics is part of the STEM block)
export const SUBJECT_TAG = { COMB: 'STEM' }
export const isKnownSubject = (s) => SUBJECTS.includes(s)
export const subjectLabel = (code) => (isKnownSubject(code) ? tr(`subject.${code}`) : code)
export const subjectName = (l) => l.title || subjectLabel(l.subject) || ''
/** CSS colour for a subject; unknown/odd codes fall back to grey (never injected raw into CSS). */
export const subjectColor = (s) => (isKnownSubject(s) ? `var(--c-${s})` : 'var(--c-other)')

export const TYPES = ['lecture', 'practice', 'lab', 'language', 'class']

/** Holiday names come from the data in Russian; translate the known ones. */
export function holidayName(name) {
  if (!name || getLang() === 'ru') return name
  if (name.includes('Независимости')) return 'Independence Day'
  if (name === 'Выходной') return tr('holiday.default')
  return name
}

export const DEFAULT_FILTERS = { group: DEFAULT_GROUP, lab: 'all', kaz: 'all', deu: 'all' }
const FILTER_OPTIONS = { group: GROUPS, lab: ['all', 'p1', 'p2'], kaz: ['all', 'A2', 'B1/B2'], deu: ['all', 'A2', 'B1/B2', 'none'] }
/** Drop unknown/corrupted filter values (e.g. edited localStorage) instead of hiding lessons. */
export const sanitizeFilters = (f) => Object.fromEntries(Object.entries(DEFAULT_FILTERS).map(([k, d]) => [k, FILTER_OPTIONS[k].includes(f?.[k]) ? f[k] : d]))

/** Days (pager pages) + weeks from schedule data. */
export function buildCalendar(data, lang = getLang()) {
  const names = tr('days')
  const short = tr('daysShort')
  const days = data.days.map((d) => {
    const dow = new Date(`${d.date}T00:00:00Z`).getUTCDay()
    return { ...d, dow, name: names[dow], short: short[dow], lang }
  })
  const weeks = []
  days.forEach((d, i) => {
    let w = weeks.find((x) => x.week === d.week)
    if (!w) weeks.push((w = { week: d.week, start: d.date, end: d.date, firstIndex: i, count: 0 }))
    w.end = d.date
    w.count++
  })
  return { days, weeks }
}

export function filterLesson(l, f) {
  if (!l.groups?.includes(f.group)) return false
  if (l.subject === 'DEU') {
    if (f.deu === 'none') return false
    if (f.deu !== 'all' && l.level && l.level !== f.deu) return false
    return true
  }
  if (l.labGroup && f.lab !== 'all' && l.labGroup !== f.lab) return false
  if (l.subject === 'KAZ' && l.level && f.kaz !== 'all' && l.level !== f.kaz) return false
  return true
}

/** date -> visible lessons (with start/end attached), sorted by slot. */
export function lessonsByDate(data, f) {
  const slots = Object.fromEntries(data.slots.map((s) => [s.n, s]))
  const map = new Map(data.days.map((d) => [d.date, []]))
  for (const l of data.lessons) {
    if (!filterLesson(l, f) || !map.has(l.date)) continue
    const s = slots[l.slot]
    if (!s) continue
    map.get(l.date).push({ ...l, start: s.start, end: s.end })
  }
  const order = { DEU: 1, KAZ: 0 }
  for (const arr of map.values()) arr.sort((a, b) => a.slot - b.slot || (order[a.subject] ?? -1) - (order[b.subject] ?? -1) || (a.level || '').localeCompare(b.level || ''))
  return map
}

export function groupBySlot(lessons) {
  const map = new Map()
  for (const l of lessons) {
    if (!map.has(l.slot)) map.set(l.slot, { slot: l.slot, start: l.start, end: l.end, s: toMin(l.start), e: toMin(l.end), lessons: [] })
    map.get(l.slot).lessons.push(l)
  }
  return [...map.values()].sort((a, b) => a.slot - b.slot)
}

/** Today (Almaty) → pager index. Sunday opens next Monday; out-of-range clamps to nearest day. */
export function indexForDate(days, iso, dow) {
  const target = dow === 0 ? addDays(iso, 1) : iso
  const exact = days.findIndex((d) => d.date === target)
  if (exact >= 0) return exact
  if (!days.length || target < days[0].date) return 0
  const next = days.findIndex((d) => d.date > target)
  return next >= 0 ? next : days.length - 1
}

export function validateSchedule(d) {
  if (!d || typeof d !== 'object' || Array.isArray(d)) return tr('valid.notObject')
  if (!Array.isArray(d.days) || !d.days.length) return tr('valid.noDays')
  if (d.days.some((x) => !isIsoDate(x?.date) || !Number.isInteger(x.week) || (x.holiday != null && typeof x.holiday !== 'string'))) return tr('valid.dayFields')
  if (!Array.isArray(d.lessons)) return tr('valid.noLessons')
  if (!Array.isArray(d.slots) || !d.slots.length || d.slots.some((s) => !s || !isHhmm(s.start) || !isHhmm(s.end))) return tr('valid.noSlots')
  for (const l of d.lessons) {
    const bad =
      !l || !l.id || !isIsoDate(l.date) || !Number.isInteger(Number(l.slot)) || Number(l.slot) < 1 || !Array.isArray(l.groups) ||
      ['subject', 'title', 'type', 'labGroup', 'level', 'teacher', 'room'].some((k) => l[k] != null && typeof l[k] !== 'string')
    if (bad) return tr('valid.badLesson', JSON.stringify(l).slice(0, 80))
  }
  return null
}

const isIsoDate = (s) => typeof s === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(s)
const isHhmm = (s) => typeof s === 'string' && /^\d{1,2}:\d{2}$/.test(s)

export const newId = () => `u${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`
