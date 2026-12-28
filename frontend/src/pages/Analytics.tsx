import { useQuery } from '@tanstack/react-query'
import { Empty, PageHeader, Query } from '@/components/app/kit'
import { getAnalytics } from '@/services'

export default function Analytics() {
  const query = useQuery({ queryKey: ['analytics'], queryFn: getAnalytics })
  const empty = <Empty text="Analytics is not designed yet. It will arrive with the backend." />
  return (
    <>
      <PageHeader title="Analytics" sub="Placeholder" />
      <Query query={query} isEmpty={(d) => d === null} empty={empty}>{() => empty}</Query>
    </>
  )
}
