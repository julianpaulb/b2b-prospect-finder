import { CompanyRecord, ContactRecord } from './types';

function parseDelimitedLine(line: string, delimiter: string): string[] {
  const result: string[] = [];
  let cur = '';
  let inQuotes = false;
  for (let i = 0; i < line.length; i++) {
    const ch = line[i];
    if (ch === '"') {
      inQuotes = !inQuotes;
    } else if (ch === delimiter && !inQuotes) {
      result.push(cur.trim());
      cur = '';
    } else {
      cur += ch;
    }
  }
  result.push(cur.trim());
  return result;
}

/**
 * Local in-memory contact CSV helper (zero credentials; all company queries go
 * through the authenticated Cloud Run API).
 */
class LocalContactStore {
  private contacts: ContactRecord[] = [];
  private companiesById: Map<number, CompanyRecord> = new Map();
  private nextContactId = 1;

  indexCompanies(companies: CompanyRecord[]) {
    for (const c of companies) {
      this.companiesById.set(c.id, c);
    }
  }

  getContactCount(): number {
    return this.contacts.length;
  }

  getContactsForCompany(company: CompanyRecord): ContactRecord[] {
    const lowerName = company.company_name.toLowerCase();
    return this.contacts.filter(
      (ct) =>
        ct.company_id === company.id ||
        (ct.company_registration_number &&
          ct.company_registration_number === company.registration_number) ||
        (ct.company_name && ct.company_name.toLowerCase() === lowerName)
    );
  }

  async uploadContactsCsv(file: File): Promise<{
    uploaded_contacts: number;
    matched_to_companies: number;
    filename: string;
  }> {
    const text = await file.text();
    const lines = text.split(/\r?\n/).filter((l) => l.trim().length > 0);
    if (lines.length < 2) {
      throw new Error('CSV file is empty');
    }
    const delim = lines[0].split(';').length > lines[0].split(',').length ? ';' : ',';
    const headers = parseDelimitedLine(lines[0].replace(/^\uFEFF/, ''), delim).map((h) =>
      h.toLowerCase().trim()
    );

    const pick = (cols: string[], names: string[]) => {
      for (const n of names) {
        const idx = headers.indexOf(n);
        if (idx !== -1 && cols[idx]) return cols[idx];
      }
      return '';
    };

    let uploaded = 0;
    let matchedCount = 0;

    for (let i = 1; i < lines.length; i++) {
      const cols = parseDelimitedLine(lines[i], delim);
      const fullName =
        pick(cols, ['full_name', 'name', 'person_name', 'director_name', 'ceo_name', 'full name']) ||
        `${pick(cols, ['first_name', 'firstname'])} ${pick(cols, ['last_name', 'lastname'])}`.trim();
      if (!fullName) continue;

      const jobTitle =
        pick(cols, ['job_title', 'title', 'role', 'position', 'job title']) || 'Director';
      const compName = pick(cols, ['company_name', 'company', 'organization', 'company name']);
      const email = pick(cols, ['email', 'email_address', 'work_email']);
      const linkedin = pick(cols, ['linkedin_url', 'linkedin']);

      let matchedComp: CompanyRecord | undefined;
      if (compName) {
        const lower = compName.toLowerCase();
        for (const comp of this.companiesById.values()) {
          if (comp.company_name.toLowerCase() === lower) {
            matchedComp = comp;
            break;
          }
        }
      }

      if (matchedComp) matchedCount++;
      uploaded++;

      this.contacts.push({
        id: this.nextContactId++,
        full_name: fullName,
        job_title: jobTitle,
        company_id: matchedComp ? matchedComp.id : null,
        company_registration_number: matchedComp?.registration_number || null,
        company_name: compName || matchedComp?.company_name || null,
        email: email || null,
        linkedin_url:
          linkedin ||
          `https://www.google.com/search?q=${encodeURIComponent(
            `site:linkedin.com/in "${fullName}" "${compName || matchedComp?.company_name || ''}"`
          )}`,
        source: `CSV Upload (${file.name})`,
      });
    }

    return {
      uploaded_contacts: uploaded,
      matched_to_companies: matchedCount,
      filename: file.name,
    };
  }
}

export const browserDb = new LocalContactStore();
