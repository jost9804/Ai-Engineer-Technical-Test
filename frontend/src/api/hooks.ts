import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'

import { request, streamEvents } from './client'
import type {
  CaseDetail,
  CaseSummary,
  DecisionInput,
  DecisionResult,
  Recommendation,
  Stats,
} from './types'

export const caseKeys = {
  all: ['cases'] as const,
  detail: (id: number) => ['cases', id] as const,
  // Under 'cases' so it refreshes whenever a case changes.
  stats: ['cases', 'stats'] as const,
}

export function useCases() {
  return useQuery({
    queryKey: caseKeys.all,
    queryFn: () => request<CaseSummary[]>('/cases'),
    refetchInterval: 15_000,
  })
}

export function useStats() {
  return useQuery({
    queryKey: caseKeys.stats,
    queryFn: () => request<Stats>('/stats'),
    refetchInterval: 15_000,
  })
}

export function useCase(id: number | null) {
  return useQuery({
    queryKey: caseKeys.detail(id ?? 0),
    queryFn: () => request<CaseDetail>(`/cases/${id}`),
    enabled: id !== null,
  })
}

/** Runs the agent and keeps the list of steps it has finished so far, for live progress. */
export function useRunCase(id: number) {
  const client = useQueryClient()
  const [steps, setSteps] = useState<string[]>([])
  const mutation = useMutation({
    mutationFn: () =>
      streamEvents<Recommendation>(`/cases/${id}/run/stream`, (event, data) => {
        if (event === 'step') setSteps((done) => [...done, (data as { step: string }).step])
      }),
    onMutate: () => setSteps([]),
    onSettled: () => client.invalidateQueries({ queryKey: caseKeys.all }),
  })
  return { ...mutation, steps }
}

export interface DecideVariables extends DecisionInput {
  /** Created once per click, so a retried request can't post a second refund. */
  idempotencyKey: string
}

export function useDecideCase(id: number) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ idempotencyKey, ...body }: DecideVariables) =>
      request<DecisionResult>(`/cases/${id}/decision`, {
        method: 'POST',
        body: JSON.stringify(body),
        headers: { 'Idempotency-Key': idempotencyKey },
      }),
    // A lost connection is safe to retry: the same key returns the same decision.
    retry: (failures, error) => failures < 2 && 'status' in error && error.status === 0,
    onSettled: () => client.invalidateQueries({ queryKey: caseKeys.all }),
  })
}
