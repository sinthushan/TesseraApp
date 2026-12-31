import { Table, Text, Title } from '@mantine/core'
import PublicFrame from '../../components/PublicFrame'

/** Published list of where customer data is stored (PRD: data residency). */
const LOCATIONS = [
  { what: 'Tickets, comments, users, company settings', where: 'Canada (AWS ca-central-1, Montréal)', service: 'Amazon RDS for PostgreSQL' },
  { what: 'File attachments', where: 'Canada (AWS ca-central-1)', service: 'Amazon S3' },
  { what: 'Backups and logs', where: 'Canada (AWS ca-central-1)', service: 'AWS Backup, Amazon CloudWatch' },
  { what: 'Emails we send (they contain ticket details)', where: 'Canada (AWS ca-central-1)', service: 'Amazon SES' },
  { what: 'Encryption keys', where: 'Canada (AWS ca-central-1)', service: 'AWS KMS' },
  { what: 'Virus scanning of attachments', where: 'Canada (AWS ca-central-1)', service: 'Amazon GuardDuty Malware Protection for S3' },
  { what: 'The website itself (no customer data)', where: 'Served from the nearest edge location; requests for your data pass through to Canada uncached', service: 'Amazon CloudFront (its TLS certificate is held in AWS us-east-1, as CloudFront requires)' },
  { what: 'Billing details only (company name, admin email, card)', where: 'United States', service: 'Stripe — never receives ticket content' },
]

export default function DataLocationsPage() {
  return (
    <PublicFrame size="lg">
      <Title order={1} fz={40} mb="xs" style={{ letterSpacing: '-0.02em' }}>Where your data is stored</Title>
      <Text c="gray.7" mb="xl" maw={640}>
        Every company's data is kept in its own isolated database schema. All customer data is
        stored in Canada, with one disclosed exception for billing.
      </Text>
      <Table.ScrollContainer minWidth={720}>
      <Table withTableBorder verticalSpacing="sm" bg="white">
        <Table.Thead>
          <Table.Tr><Table.Th>Data</Table.Th><Table.Th>Location</Table.Th><Table.Th>Service</Table.Th></Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {LOCATIONS.map((row) => (
            <Table.Tr key={row.what}><Table.Td>{row.what}</Table.Td><Table.Td>{row.where}</Table.Td><Table.Td>{row.service}</Table.Td></Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
      </Table.ScrollContainer>
    </PublicFrame>
  )
}
