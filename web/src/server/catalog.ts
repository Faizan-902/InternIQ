import type { ListingSource } from '../types';

const entries = [
  ['google', 'Google', 'Software Engineering Intern', 'Bengaluru', 'https://www.google.com/about/careers/applications/students/', 'Python,Data Structures,Algorithms'],
  ['microsoft', 'Microsoft', 'AI Intern', 'Bengaluru', 'https://careers.microsoft.com/v2/global/en/students', 'Python,PyTorch,SQL'],
  ['amazon', 'Amazon', 'Frontend Intern', 'Bengaluru', 'https://www.amazon.jobs/content/en/career-programs/university', 'JavaScript,React,TypeScript'],
  ['razorpay', 'Razorpay', 'Backend Engineering Intern', 'Bengaluru', 'https://razorpay.com/jobs/', 'Go,SQL,REST API'],
  ['zerodha', 'Zerodha', 'Platform Engineering Intern', 'Bengaluru', 'https://zerodha.com/careers/', 'Python,Linux,PostgreSQL'],
  ['swiggy', 'Swiggy', 'Data Science Intern', 'Bengaluru', 'https://careers.swiggy.com/', 'Python,SQL,Pandas'],
  ['atlassian', 'Atlassian', 'Software Engineer Intern', 'Remote', 'https://www.atlassian.com/company/careers/earlycareers', 'Java,Git,Data Structures'],
  ['adobe', 'Adobe', 'Machine Learning Intern', 'Bengaluru', 'https://careers.adobe.com/', 'Python,Machine Learning,PyTorch'],
  ['salesforce', 'Salesforce', 'Software Engineer Intern', 'Hyderabad', 'https://careers.salesforce.com/', 'Java,SQL,Git'],
  ['flipkart', 'Flipkart', 'Software Development Intern', 'Bengaluru', 'https://www.flipkartcareers.com/', 'Java,Algorithms,Data Structures'],
  ['nvidia', 'NVIDIA', 'Deep Learning Intern', 'Bengaluru', 'https://www.nvidia.com/en-us/about-nvidia/careers/', 'Python,C++,PyTorch'],
  ['ibm', 'IBM', 'Cloud Engineering Intern', 'Remote', 'https://www.ibm.com/careers/', 'Python,Linux,Docker'],
] as const;

export const catalog: ListingSource[] = entries.map(([id, company, role, location, url, skills], index) => ({
  id: `catalog-${id}`, company, role, location, url, source: 'catalog',
  description: `Curated practice opportunity for ${role} at ${company}. The link leads to the employer's careers site. The deadline and requirements belong to the practice scenario. Confirm current openings directly with the employer.`,
  requiredSkills: skills.split(','), eligibleYears: [2026, 2027, 2028, 2029],
  branches: ['Computer Science', 'Information Technology', 'Artificial Intelligence', 'Data Science'],
  deadlineDate: `2026-12-${String(12 + index).padStart(2, '0')}`,
}));

catalog.push(
  {
    id: 'catalog-fee-example', company: 'Unverified Portal Listing', role: 'Data Analyst Intern', location: 'Remote',
    description: 'Applicants must pay a registration fee before interview scheduling. Contact example@gmail.com.',
    requiredSkills: ['SQL'], eligibleYears: [], branches: [], deadlineDate: null,
    url: 'https://forms.gle/example', source: 'catalog',
  },
  {
    id: 'catalog-contact-example', company: 'Unknown', role: 'Fast-track Software Intern', location: 'Remote',
    description: 'Instant selection without interview. Submit your bank account details before joining.',
    requiredSkills: ['Python'], eligibleYears: [], branches: [], deadlineDate: null,
    url: 'https://tinyurl.com/example', source: 'catalog',
  },
);

export const trustedCatalog = new Map(catalog.slice(0, entries.length).map((listing) => [listing.id, listing]));
