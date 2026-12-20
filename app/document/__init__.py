"""
Parts of document processing: from a link on a crawled page to the text stored as a crawl page.

link (links.py) → download (downloader.py) → file check (file_check.py) → text (extraction/)
→ page content (page_content.py) → storage decision (storage_decision.py)

The orchestration lives in app/service/document_crawler_service.py.
"""
