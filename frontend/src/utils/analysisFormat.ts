import { formatTime } from './format'
import type { SummaryChapter } from '../api/types'

// Type guards for smart result detection
interface SummaryShape {
  summary: string
  chapters: SummaryChapter[]
  llm_provider?: string | null
  llm_model?: string | null
}

interface ProtocolShape {
  title: string
  participants: string[]
  key_points: Array<{ topic: string; speaker: string; timestamp: number | null; content: string }>
  decisions: Array<{ decision: string; timestamp: number | null }>
  action_items: Array<{ task: string; assignee: string; timestamp: number | null }>
  llm_provider?: string | null
  llm_model?: string | null
}

export function isSummaryShape(result: unknown): result is SummaryShape {
  if (!result || typeof result !== 'object') return false
  const r = result as Record<string, unknown>
  return typeof r.summary === 'string' && Array.isArray(r.chapters)
}

export function isProtocolShape(result: unknown): result is ProtocolShape {
  if (!result || typeof result !== 'object') return false
  const r = result as Record<string, unknown>
  return typeof r.title === 'string' && Array.isArray(r.key_points) && Array.isArray(r.decisions) && Array.isArray(r.action_items)
}

function formatResult(result: unknown, t: (key: string) => string, format: 'text' | 'markdown'): string {
  const md = format === 'markdown'

  if (isSummaryShape(result)) {
    let out = result.summary + '\n'
    if (result.chapters.length > 0) {
      out += '\n'
      result.chapters.forEach((ch, i) => {
        const times = `${formatTime(ch.start_time)} — ${formatTime(ch.end_time)}`
        out += md
          ? `### ${i + 1}. ${ch.title}\n*${times}*\n\n${ch.summary}\n\n`
          : `${i + 1}. ${ch.title} [${times}]\n${ch.summary}\n\n`
      })
    }
    return out.trimEnd()
  }

  if (isProtocolShape(result)) {
    let out = md
      ? `# ${t('editor.protocol')}: ${result.title}\n\n**${t('editor.participants')}:** ${result.participants.join(', ')}\n`
      : `${t('editor.protocol')}: ${result.title}\n${t('editor.participants')}: ${result.participants.join(', ')}\n`

    if (result.key_points.length > 0) {
      out += md ? `\n## ${t('editor.keyPoints')}\n\n` : `\n${t('editor.keyPoints').toUpperCase()}\n`
      result.key_points.forEach((kp, i) => {
        const ts = kp.timestamp !== null ? `[${formatTime(kp.timestamp)}] ` : ''
        out += md
          ? `${i + 1}. **${ts}${kp.speaker}** — ${kp.topic}\n   ${kp.content}\n\n`
          : `${i + 1}. ${ts}${kp.speaker} — ${kp.topic}\n   ${kp.content}\n\n`
      })
    }
    if (result.decisions.length > 0) {
      out += md ? `## ${t('editor.decisions')}\n\n` : `${t('editor.decisions').toUpperCase()}\n`
      result.decisions.forEach((d, i) => {
        const ts = d.timestamp !== null
          ? (md ? `**[${formatTime(d.timestamp)}]** ` : `[${formatTime(d.timestamp)}] `)
          : ''
        out += `${i + 1}. ${ts}${d.decision}\n\n`
      })
    }
    if (result.action_items.length > 0) {
      out += md ? `## ${t('editor.actionItems')}\n\n` : `${t('editor.actionItems').toUpperCase()}\n`
      result.action_items.forEach((ai, i) => {
        const ts = ai.timestamp !== null
          ? (md ? ` *(${formatTime(ai.timestamp)})*` : ` (${formatTime(ai.timestamp)})`)
          : ''
        out += md
          ? `- [ ] **${ai.assignee}** — ${ai.task}${ts}\n`
          : `${i + 1}. ${ai.assignee} — ${ai.task}${ts}\n\n`
      })
    }
    return out.trimEnd()
  }

  if (typeof result === 'string') return result
  return JSON.stringify(result, null, 2)
}

export const resultToText = (result: unknown, t: (key: string) => string) => formatResult(result, t, 'text')
export const resultToMarkdown = (result: unknown, t: (key: string) => string) => formatResult(result, t, 'markdown')

// Individual analysis card that loads its own data on expand
