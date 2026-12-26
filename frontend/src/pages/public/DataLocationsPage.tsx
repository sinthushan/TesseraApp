import { Container, Table, Text, Title } from '@mantine/core'

/** Published list of where customer data is stored (PRD: data residency). */
const LOCATIONS = [
  { what: 'Tickets, comments, users, company settings', where: 'Canada (AWS ca-central-1, Montréal)', service: 'Amazon RDS for PostgreSQL' },
  { what: 'File attachments', where: 'Canada (AWS ca-central-1)', service: 'Amazon S3' },
  { what: 'Backups and logs', where: 'Canada (AWS ca-central-1)', service: 'AWS Backup, Amazon CloudWatch' },
  { what: 'Emails we send (they contain ticket details)', where: 'Canada (AWS ca-central-1)', service: 'Amazon SES' },
  { what: 'Encryption keys', where: 'Canada (AWS ca-central-1)', service: 'AWS KMS' },
  { what: 'Billing details only (company name, admin email, card)', where: 'United States', service: 'Stripe — never receives ticket content' },
]

export default function DataLocationsPage() {
  return (
    <Container size="md" py={60}>
      <Title order={2} mb="xs">Where your data is stored</Title>
      <Text c="dimmed" mb="lg">
        Every company's data is kept in its own isolated database schema. All customer data is
        stored in Canada, with one disclosed exception for billing.
      </Text>
      <Table striped withTableBorder>
        <Table.Thead>
          <Table.Tr><Table.Th>Data</Table.Th><Table.Th>Location</Table.Th><Table.Th>Service</Table.Th></Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {LOCATIONS.map((row) => (
            <Table.Tr key={row.what}><Table.Td>{row.what}</Table.Td><Table.Td>{row.where}</Table.Td><Table.Td>{row.service}</Table.Td></Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
    </Container>
  )
}
