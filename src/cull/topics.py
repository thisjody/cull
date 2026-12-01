"""The production requests, verbatim.

Source: TREC 2009 Legal Track, Complaint J, "Plaintiff's Requests for Production
of Documents", First Set of Requests (pp. 16-17):
    https://trec-legal.umiacs.umd.edu/topics/LT09_Complaint_J_final.pdf
The 2010 learning task reused the 2009 interactive topics 201-207 (TREC 2010
Legal Track overview, section 4). The 2010 interactive-task guidelines
(itg10_final.pdf) do not restate them.

The query is the request text only: the numbered request paragraph, nothing else.
Not used: the complaint's narrative, its general definitions (paragraphs 4-9) and
definition 10 ("Prepay Transactions"), which glosses request 201. Using only the
request keeps all three topics on the same footing and is what a keyword searcher
would type first. Line breaks from the PDF are joined with single spaces; the
PDF's curly quotes and apostrophes are written as plain ASCII.
"""

SOURCE_URL = "https://trec-legal.umiacs.umd.edu/topics/LT09_Complaint_J_final.pdf"

REQUESTS: dict[int, str] = {
    201: (
        "All documents or communications that describe, discuss, refer to, report on, "
        "or relate to the Company's engagement in structured commodity transactions "
        'known as "prepay transactions."'
    ),
    202: (
        "All documents or communications that describe, discuss, refer to, report on, "
        "or relate to the Company's engagement in transactions that the Company "
        "characterized as compliant with FAS 140 (or its predecessor FAS 125)."
    ),
    206: (
        "All documents or communications that describe, discuss, refer to, report on, "
        "or relate to any discussion(s), communication(s), or contact(s) with financial "
        "analyst(s), or with the firm(s) that employ them, regarding (i) the Company's "
        "financial condition, (ii) analysts' coverage of the Company and/or its "
        "financial condition, (iii) analysts' rating of the Company's stock, or (iv) "
        "the impact of an analyst's coverage of the Company on the business "
        "relationship between the Company and the firm that employs the analyst."
    ),
}
