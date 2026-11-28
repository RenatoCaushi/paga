# Albanian Salary Calculator · 2026

**Live demo:** https://llogaritpagen.onrender.com

A Django web application that calculates net salary from gross (and gross from net) in Albania: social security, health insurance, personal income tax and the total cost to the employer.

## Features
- Gross → net and net → gross calculation
- Full salary breakdown in a table and a chart
- Total employer cost
- Rates are separated from the formula (`calculator/payroll.py`), so they can be updated easily each year

## 2026 Rates
- Social security: 9.5% employee, 15% employer, up to a ceiling of 186,416 ALL per month
- Health insurance: 1.7% each, no ceiling
- Minimum wage: 50,000 ALL
- Income tax: 0 up to 50,000 ALL; above that, 13% on (salary − 30,000) up to 200,000; 23% above 200,000

> Results are informative only and based on 2026 rates. For official decisions, consult an accountant or the General Directorate of Taxation.

## Tech Stack
Python, Django, Chart.js, deployed on Render

## Installation
```bash
git clone https://github.com/RenatoCaushi/paga.git
cd paga
python -m venv myEnv
myEnv\Scripts\activate        # Windows
pip install -r requirements.txt
python manage.py runserver
```
After `runserver`, open in your browser: http://127.0.0.1:8000/

## Author
Renato Çaushi