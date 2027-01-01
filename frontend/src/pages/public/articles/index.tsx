import { Anchor, Box, Stack, Text, Title } from '@mantine/core'
import { Navigate, useParams } from 'react-router-dom'
import PublicFrame from '../../../components/PublicFrame'
import { ARTICLES, publishedOn } from '../../../lib/articles'
import { BRAND } from '../../../theme'
import { ARTICLE_BODIES } from './registry'

/** /articles/:slug */
export function ArticlePage() {
  const { slug } = useParams()
  const Body = ARTICLE_BODIES[`/articles/${slug}`]
  return Body ? <Body /> : <Navigate to="/articles" replace />
}

/** /articles */
export default function ArticlesPage() {
  return (
    <PublicFrame size={720}>
      <Box maw={680}>
        <Title order={1} fz={40} c={BRAND.lapis} mb={8} style={{ letterSpacing: '-0.02em' }}>Articles</Title>
        <Text c="gray.8" fz={18} lh={1.55} mb={40}>
          Practical notes on handling requests between the teams inside a company.
        </Text>
        <Stack component="ul" gap={32} p={0} m={0} style={{ listStyle: 'none' }}>
          {ARTICLES.map((a) => (
            <Box component="li" key={a.path}>
              <Title order={2} fz={22} lh={1.3}>
                <Anchor href={a.path} c={BRAND.lapis} fz="inherit" fw="inherit" lh="inherit" underline="hover">{a.heading ?? a.title}</Anchor>
              </Title>
              <Text c="dimmed" size="sm" mt={4}><time dateTime={a.published}>{publishedOn(a.published!)}</time></Text>
              <Text c="gray.8" mt={6} lh={1.6}>{a.description}</Text>
            </Box>
          ))}
        </Stack>
      </Box>
    </PublicFrame>
  )
}
