from acquisition import fetch_qualcomm_jobs

if __name__ == '__main__':
    # example: fetch 5 Qualcomm engineer jobs in India
    res = fetch_qualcomm_jobs(query='engineer', location='India', max_results=5, allow_html_fallback=True)
    print('total_results:', res['total_results'])
    for j in res['results']:
        print(j['title'], '-', j['job_url'])
