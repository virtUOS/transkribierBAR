import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Button } from '../Button'

interface PresetItem {
  id: string
  name: string
}

interface PresetSelectProps {
  presets: PresetItem[]
  selectedId: string | null
  onSelect: (id: string | null) => void
  onSave: (name: string) => void
  placeholder?: string
  hideDropdown?: boolean
  saveDisabled?: boolean
}

export function PresetSelect({ presets, selectedId, onSelect, onSave, placeholder, hideDropdown, saveDisabled = false }: PresetSelectProps) {
  const { t } = useTranslation()
  const [showSave, setShowSave] = useState(false)
  const [saveName, setSaveName] = useState('')

  const handleSave = () => {
    const trimmed = saveName.trim()
    if (!trimmed || saveDisabled) return
    onSave(trimmed)
    setSaveName('')
    setShowSave(false)
  }

  return (
    <div className="flex items-center gap-2">
      {!hideDropdown && (
        <select
          value={selectedId || ''}
          onChange={(e) => onSelect(e.target.value || null)}
          className="bg-gray-700 text-white text-sm rounded px-3 py-1.5 min-w-[140px]"
        >
          <option value="">{placeholder || t('presets.selectPreset')}</option>
          {presets.map((p) => (
            <option key={p.id} value={p.id}>{p.name}</option>
          ))}
        </select>
      )}

      {showSave ? (
        <div className="flex items-center gap-1">
          <input
            type="text"
            value={saveName}
            onChange={(e) => setSaveName(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter') handleSave(); if (e.key === 'Escape') setShowSave(false) }}
            placeholder={t('presets.namePlaceholder')}
            className="bg-gray-700 text-white text-sm rounded px-2 py-1 w-36"
            autoFocus
          />
          <Button onClick={handleSave} disabled={saveDisabled} variant="primary" tone="green" className="px-1">
            ✓
          </Button>
          <Button onClick={() => setShowSave(false)} variant="icon" className="px-1 hover:text-red-400">
            ✕
          </Button>
        </div>
      ) : (
        <Button
          onClick={() => setShowSave(true)}
          disabled={saveDisabled}
          variant="secondary"
          className="px-1 py-0 whitespace-nowrap"
        >
          {t('presets.saveAs')}
        </Button>
      )}
    </div>
  )
}
