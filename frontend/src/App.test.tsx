import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import type { CompareResult } from './api'
import App from './App'

const api = vi.hoisted(() => ({
  getUploads: vi.fn(), getCompare: vi.fn(), getKanban: vi.fn(),
  getStreetMappings: vi.fn(), deleteUpload: vi.fn(), getCommunities: vi.fn(),
}))
vi.mock('@/api', () => api)
vi.mock('@/components/UploadZone', () => ({ UploadZone: ({ onUpload }: { onUpload: () => void }) => <button onClick={onUpload}>Fixture upload completed</button> }))
vi.mock('@/components/KanbanBoard', () => ({ KanbanBoard: () => <div>Fixture board</div> }))

const uploads = ['2026-10-01', '2026-10-01', '2026-09-25'].map((date, i) => ({
  id: i + 1, filename: `${date}-${i}.csv`, report_date: date,
  row_count_raw: 19, row_count_after_scope: 19, uploaded_at: date,
}))
const comparison = (count: number): CompareResult => ({
  from_report: { date: '2026-09-25', filename: '' }, to_report: { date: '2026-10-01', filename: '' },
  transitions: [], summary: [{ from: 'New Application', to: 'Plan Review', count }],
})

beforeEach(() => {
  vi.clearAllMocks()
  localStorage.clear()
  api.getUploads.mockResolvedValue(uploads)
  api.getCompare.mockResolvedValue(comparison(1))
  api.getKanban.mockResolvedValue({ columns: [] })
  api.getStreetMappings.mockResolvedValue([])
  api.getCommunities.mockResolvedValue([{ name: 'Shellstone', count: 4, permits: [] }])
})

describe('report snapshot synchronization', () => {
  it('uses distinct dates and refreshes the board and counts after a same-date revision', async () => {
    render(<App />)
    await screen.findByText('Shellstone (4)')
    await waitFor(() => expect(api.getKanban).toHaveBeenLastCalledWith(undefined, '2026-10-01', '2026-09-25'))
    const calls = api.getKanban.mock.calls.length
    api.getCommunities.mockResolvedValue([{ name: 'Shellstone', count: 5, permits: [] }])
    fireEvent.click(screen.getByText('Fixture upload completed'))
    await screen.findByText('Shellstone (5)')
    await waitFor(() => expect(api.getKanban.mock.calls.length).toBeGreaterThan(calls))
  })

  it('shows the kanban lanes without a status change row above them', async () => {
    render(<App />)
    await screen.findByText('Fixture board')
    expect(screen.queryByText('Changes:')).not.toBeInTheDocument()
    expect(api.getCompare).not.toHaveBeenCalled()
  })
})
