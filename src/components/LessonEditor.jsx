import { useEffect, useState } from 'react'
import Sheet, { Section, Segmented } from './Sheet'
import { GROUPS, SUBJECTS, TYPES, isKnownSubject, newId, subjectLabel } from '../lib/schedule'
import { useT } from '../lib/i18n'
import { fmtShortDate, fmtTime } from '../lib/time'

const BLANK = { subject: 'EE', title: '', type: 'lecture', labGroup: null, level: null, teacher: '', room: '' }
const DEFAULT_TYPE = { EE: 'lecture', HIS: 'lecture', STEM: 'class', COMB: 'class', KAZ: 'language', DEU: 'language' }

/**
 * mode: 'new' | 'edit' | 'duplicate'; lesson: source lesson (or {date, groups} for new).
 */
export default function LessonEditor({ state, days, slots, onSave, onDelete, onClose }) {
  const { t } = useT()
  const open = !!state
  const [f, setF] = useState(null)

  useEffect(() => {
    if (!state) return
    const l = state.lesson
    setF({
      ...BLANK,
      ...l,
      id: state.mode === 'edit' ? l.id : newId(),
      groups: [...(l.groups || [])],
      slot: l.slot || 1,
      custom: !!l.title || (l.subject && !isKnownSubject(l.subject)),
      teacher: l.teacher || '',
      room: l.room || '',
    })
  }, [state])

  if (!f) return <Sheet open={false} onClose={onClose} title="" z={70} />
  const set = (k) => (v) => setF((x) => ({ ...x, [k]: v }))
  const toggleGroup = (g) => setF((x) => ({ ...x, groups: x.groups.includes(g) ? x.groups.filter((y) => y !== g) : GROUPS.filter((y) => y === g || x.groups.includes(y)) }))
  const valid = f.groups.length > 0 && f.date && f.slot && (f.custom ? f.title.trim() : f.subject)

  const save = () => {
    const out = {
      id: f.id,
      date: f.date,
      slot: Number(f.slot),
      groups: f.groups,
      subject: f.custom ? (f.subject && !isKnownSubject(f.subject) ? f.subject : 'OTHER') : f.subject,
      type: f.type,
      labGroup: f.type === 'lab' ? f.labGroup : null,
      level: f.level,
      teacher: f.teacher.trim() || null,
      room: f.room.trim() || null,
      raw: f.raw || null,
    }
    if (f.custom) out.title = f.title.trim()
    onSave(out, state.mode)
  }

  const title = state?.mode === 'edit' ? t('editor.edit') : state?.mode === 'duplicate' ? t('editor.duplicate') : t('editor.new')

  return (
    <Sheet
      open={open}
      onClose={onClose}
      title={title}
      z={70}
      left={
        <button className="press border-0 bg-transparent p-0 text-[17px] text-accent" onClick={onClose}>
          {t('common.cancel')}
        </button>
      }
      right={
        <button className="press border-0 bg-transparent p-0 text-[17px] font-semibold text-accent disabled:opacity-30" disabled={!valid} onClick={save}>
          {t('admin.save')}
        </button>
      }
    >
      <Section title={t('editor.groups')} footer={t('editor.groupsFooter')}>
        <div className="grid grid-cols-5 gap-1.5">
          {GROUPS.map((g) => (
            <button key={g} className={`group-chip press ${f.groups.includes(g) ? 'is-on' : ''}`} onClick={() => toggleGroup(g)}>
              {g.replace('26-', '​26-')}
            </button>
          ))}
        </div>
        <button className="mt-2 border-0 bg-transparent p-0 text-[13px] text-accent" onClick={() => set('groups')(f.groups.length === GROUPS.length ? [] : [...GROUPS])}>
          {f.groups.length === GROUPS.length ? t('editor.none') : t('editor.all')}
        </button>
      </Section>

      <Section title={t('editor.when')}>
        <div className="grid grid-cols-2 gap-2">
          <label className="block">
            <span className="mb-1 block text-[12.5px] text-label2">{t('editor.date')}</span>
            <select className="field w-full" value={f.date} onChange={(e) => set('date')(e.target.value)}>
              {days.map((d) => (
                <option key={d.date} value={d.date}>
                  {d.short} {fmtShortDate(d.date)} · {t('editor.weekShort', d.week)}
                </option>
              ))}
            </select>
          </label>
          <label className="block">
            <span className="mb-1 block text-[12.5px] text-label2">{t('editor.slot')}</span>
            <select className="field w-full" value={f.slot} onChange={(e) => set('slot')(Number(e.target.value))}>
              {slots.map((s) => (
                <option key={s.n} value={s.n}>
                  {s.n} · {fmtTime(s.start)}–{fmtTime(s.end)}
                </option>
              ))}
            </select>
          </label>
        </div>
      </Section>

      <Section title={t('editor.subject')}>
        <select
          className="field w-full"
          value={f.custom ? '__custom' : f.subject}
          onChange={(e) => {
            const v = e.target.value
            if (v === '__custom') setF((x) => ({ ...x, custom: true }))
            else setF((x) => ({ ...x, custom: false, title: '', subject: v, type: DEFAULT_TYPE[v] || x.type, level: v === 'KAZ' || v === 'DEU' ? x.level : null }))
          }}
        >
          {SUBJECTS.map((k) => (
            <option key={k} value={k}>
              {subjectLabel(k)} ({k})
            </option>
          ))}
          <option value="__custom">{t('editor.custom')}</option>
        </select>
        {f.custom && <input className="field mt-2 w-full" placeholder={t('editor.customPlaceholder')} maxLength={80} value={f.title} onChange={(e) => set('title')(e.target.value)} />}

        <span className="mt-3 mb-1 block text-[12.5px] text-label2">{t('editor.type')}</span>
        <select className="field w-full" value={f.type} onChange={(e) => set('type')(e.target.value)}>
          {TYPES.map((type) => (
            <option key={type} value={type}>
              {t(`type.${type}`)}
            </option>
          ))}
        </select>

        {f.type === 'lab' && (
          <>
            <span className="mt-3 mb-1 block text-[12.5px] text-label2">{t('editor.subgroup')}</span>
            <Segmented
              label={t('editor.subgroup')}
              value={f.labGroup}
              onChange={set('labGroup')}
              options={[
                { value: null, label: t('editor.no') },
                { value: 'p1', label: t('lab.p1') },
                { value: 'p2', label: t('lab.p2') },
              ]}
            />
          </>
        )}

        <span className="mt-3 mb-1 block text-[12.5px] text-label2">{t('editor.level')}</span>
        <Segmented
          label={t('editor.level')}
          value={f.level}
          onChange={set('level')}
          options={[
            { value: null, label: t('editor.no') },
            { value: 'A2', label: 'A2' },
            { value: 'B1/B2', label: 'B1/B2' },
          ]}
        />
      </Section>

      <Section title={t('editor.details')}>
        <div className="grid grid-cols-2 gap-2">
          <label className="block">
            <span className="mb-1 block text-[12.5px] text-label2">{t('editor.teacher')}</span>
            <input className="field w-full" placeholder="Ким Р.Е." maxLength={80} value={f.teacher} onChange={(e) => set('teacher')(e.target.value)} />
          </label>
          <label className="block">
            <span className="mb-1 block text-[12.5px] text-label2">{t('editor.room')}</span>
            <input className="field w-full" placeholder="Д305" maxLength={20} value={f.room} onChange={(e) => set('room')(e.target.value)} />
          </label>
        </div>
      </Section>

      {state?.mode === 'edit' && (
        <button className="press mb-6 w-full rounded-xl border-0 bg-card py-3 text-[16px] text-[var(--c-danger)]" onClick={() => onDelete(f)}>
          {t('editor.deletePair')}
        </button>
      )}
    </Sheet>
  )
}
