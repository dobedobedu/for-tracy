import { describe, it, expect } from 'vitest'
import { render, screen } from '@testing-library/react'
import { ReportCheckNote } from './ReportCheckNote'

const dates = { from_date: '2026-12-01', to_date: '2026-12-15' }

describe('ReportCheckNote', () => {
  it('stays hidden when the reports match', () => {
    const { container } = render(<ReportCheckNote check={{ ...dates, only_in_newer: 0, only_in_older: 0 }} />)
    expect(container).toBeEmptyDOMElement()
  })
  it('explains older homes in plain words', () => {
    render(<ReportCheckNote check={{ ...dates, only_in_newer: 333, only_in_older: 0 }} />)
    expect(screen.getByText(/The Dec 15 report has 333 homes from earlier that the Dec 1 one left out/)).toBeInTheDocument()
    expect(screen.queryByText(/is missing/)).not.toBeInTheDocument()
  })
  it('warns when homes dropped out of the newer report', () => {
    render(<ReportCheckNote check={{ ...dates, only_in_newer: 0, only_in_older: 1 }} />)
    expect(screen.getByText(/The Dec 15 report is missing 1 home that the Dec 1 one had/)).toBeInTheDocument()
  })
})
