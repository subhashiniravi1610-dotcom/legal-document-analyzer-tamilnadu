"""
Authoritative Legal Source Registry (Phase 7 - Post-Audit).
Registers Central and Tamil Nadu property, registration, stamp, succession,
planning, and revenue legislation with official URLs, effective dates,
amendment history, and audited verification statuses.

Audit Principles:
- Never mark a source VERIFIED_OFFICIAL merely because it has an official domain or was ingested.
- Generic government homepages (e.g. tn.gov.in, eservices.tn.gov.in) are marked UNVERIFIED.
- Struck-down / superseded provisions (e.g. TN Registration Rule 55A(i)) are marked OUTDATED.
- Curated statutory summaries without an ingested verbatim official PDF have page_number=None and
  status NEEDS_REVIEW until full official PDF text & page numbers are verified.
- Each chunk represents a single Section or Rule (never mixing multiple sections into one citation).
"""

from typing import Any, Dict, List
from app.database.connection import get_db_session
from app.database.models import LegalAmendment, LegalChunk, LegalSource, utc_now
from app.services.legal_rag.vector_store import LegalVectorStore
from app.config import logger


DEFAULT_LEGAL_REGISTRY: List[Dict[str, Any]] = [
    # -------------------------------------------------------------------------
    # CENTRAL LEGISLATION (India Code Handles - Summary Text Pending Verbatim PDF)
    # -------------------------------------------------------------------------
    {
        "title": "Transfer of Property Act, 1882 (Act No. 4 of 1882)",
        "act_name": "Transfer of Property Act, 1882",
        "jurisdiction": "Central",
        "category": "Act",
        "source_url": "https://www.indiacode.nic.in/handle/123456789/2338",
        "official_publisher": "India Code (Ministry of Law and Justice)",
        "publication_date": "1882-02-17",
        "commencement_date": "1882-07-01",
        "effective_from": "1882-07-01",
        "effective_to": None,
        "amendment_history": "Amended by Act 20 of 1929; Act 48 of 2001.",
        "legal_status": "ENACTED_OPERATIVE",
        "verification_status": "NEEDS_REVIEW",
        "amendments": [
            {
                "amendment_reference": "Transfer of Property (Amendment) Act, 1929 (Act 20 of 1929)",
                "publication_date": "1929-10-01",
                "commencement_date": "1930-04-01",
                "affected_sections": "Sections 3, 53A, 58, 92, 100",
                "description": "Inserted Section 53A (Part Performance) and clarified notice, attestation, and mortgage provisions.",
            }
        ],
        "provisions": [
            {
                "chapter": "Chapter II - Of Transfers of Property by Act of Parties",
                "section_number": "Section 8",
                "page_number": None,
                "language": "English",
                "effective_from": "1882-07-01",
                "text": "Section 8 - Operation of transfer: Unless a different intention is expressed or necessarily implied, a transfer of property passes forthwith to the transferee all the interest which the transferor is then capable of passing in the property and in the legal incidents thereof.",
            },
            {
                "chapter": "Chapter III - Of Sales of Immoveable Property",
                "section_number": "Section 54",
                "page_number": None,
                "language": "English",
                "effective_from": "1882-07-01",
                "text": "Section 54 - 'Sale' defined: 'Sale' is a transfer of ownership in exchange for a price paid or promised or part-paid and part-promised. Such transfer, in the case of tangible immoveable property of the value of one hundred rupees and upwards, or in the case of a reversion or other intangible thing, can be made only by a registered instrument. A contract for the sale of immoveable property does not, of itself, create any interest in or charge on such property.",
            },
            {
                "chapter": "Chapter IV - Of Mortgages of Immoveable Property and Charges",
                "section_number": "Section 58",
                "page_number": None,
                "language": "English",
                "effective_from": "1882-07-01",
                "text": "Section 58 - 'Mortgage', 'mortgagor', 'mortgagee', 'mortgage-money' and 'mortgage-deed' defined: A mortgage is the transfer of an interest in specific immoveable property for the purpose of securing the payment of money advanced or to be advanced by way of loan, an existing or future debt, or the performance of an engagement which may give rise to a pecuniary liability.",
            },
            {
                "chapter": "Chapter VII - Of Gifts",
                "section_number": "Section 122",
                "page_number": None,
                "language": "English",
                "effective_from": "1882-07-01",
                "text": "Section 122 - 'Gift' defined: 'Gift' is the transfer of certain existing moveable or immoveable property made voluntarily and without consideration, by one person, called the donor, to another, called the donee, and accepted by or on behalf of the donee during the lifetime of the donor.",
            },
            {
                "chapter": "Chapter VII - Of Gifts",
                "section_number": "Section 123",
                "page_number": None,
                "language": "English",
                "effective_from": "1882-07-01",
                "text": "Section 123 - Transfer how effected: For the purpose of making a gift of immoveable property, the transfer must be effected by a registered instrument signed by or on behalf of the donor, and attested by at least two witnesses.",
            },
        ],
    },
    {
        "title": "Registration Act, 1908 (Act No. 16 of 1908)",
        "act_name": "Registration Act, 1908",
        "jurisdiction": "Central",
        "category": "Act",
        "source_url": "https://www.indiacode.nic.in/handle/123456789/13231",
        "official_publisher": "India Code (Ministry of Law and Justice)",
        "publication_date": "1908-12-18",
        "commencement_date": "1909-01-01",
        "effective_from": "1909-01-01",
        "effective_to": None,
        "amendment_history": "Amended by Act 48 of 2001; Registration (Tamil Nadu Amendment) Act, 2012 (w.e.f. 01-12-2012).",
        "legal_status": "ENACTED_OPERATIVE",
        "verification_status": "NEEDS_REVIEW",
        "amendments": [
            {
                "amendment_reference": "Registration (Tamil Nadu Amendment) Act, 2012",
                "publication_date": "2012-11-29",
                "commencement_date": "2012-12-01",
                "affected_sections": "Section 17(1)(g)-(i)",
                "description": "Made instruments of agreement relating to deposit of title deeds, power of attorney relating to immovable property, and construction agreements compulsorily registrable in Tamil Nadu.",
            }
        ],
        "provisions": [
            {
                "chapter": "Part III - Of Registrable Documents",
                "section_number": "Section 17",
                "page_number": None,
                "language": "English",
                "effective_from": "1909-01-01",
                "text": "Section 17 - Documents of which registration is compulsory: Non-testamentary instruments which purport or operate to create, declare, assign, limit or extinguish, whether in present or in future, any right, title or interest, whether vested or contingent, of the value of one hundred rupees and upwards, to or in immovable property must be compulsorily registered.",
            },
            {
                "chapter": "Part IV - Of the Time of Presentation",
                "section_number": "Section 23",
                "page_number": None,
                "language": "English",
                "effective_from": "1909-01-01",
                "text": "Section 23 - Time for presenting documents: Subject to the provisions contained in sections 24, 25 and 26, no document other than a will shall be accepted for registration unless presented for that purpose to the proper officer within four months from the date of its execution.",
            },
            {
                "chapter": "Part X - Of the Effects of Registration and Non-Registration",
                "section_number": "Section 49",
                "page_number": None,
                "language": "English",
                "effective_from": "1909-01-01",
                "text": "Section 49 - Effect of non-registration of documents required to be registered: No document required by section 17 or by any provision of the Transfer of Property Act, 1882 to be registered shall affect any immovable property comprised therein, or confer any power to adopt, or be received as evidence of any transaction affecting such property or conferring such power, unless it has been registered (subject to the proviso for collateral transaction or specific performance).",
            },
        ],
    },
    {
        "title": "Indian Stamp Act, 1899 (with Tamil Nadu Amendments)",
        "act_name": "Indian Stamp Act, 1899",
        "jurisdiction": "Central",
        "category": "Act",
        "source_url": "https://www.indiacode.nic.in/handle/123456789/2331",
        "official_publisher": "India Code / Tamil Nadu Registration Department",
        "publication_date": "1899-01-27",
        "commencement_date": "1899-07-01",
        "effective_from": "1899-07-01",
        "effective_to": None,
        "amendment_history": "Tamil Nadu Schedule I-A rates and Section 47-A undervaluation reference procedures.",
        "legal_status": "ENACTED_OPERATIVE",
        "verification_status": "NEEDS_REVIEW",
        "amendments": [],
        "provisions": [
            {
                "chapter": "Chapter IV - Instruments Not Duly Stamped",
                "section_number": "Section 35",
                "page_number": None,
                "language": "English",
                "effective_from": "1899-07-01",
                "text": "Section 35 - Instruments not duly stamped inadmissible in evidence: No instrument chargeable with duty shall be admitted in evidence for any purpose by any person having by law or consent of parties authority to receive evidence, or shall be acted upon, registered or authenticated, unless such instrument is duly stamped.",
            },
            {
                "chapter": "Chapter IV - Tamil Nadu Amendment (Undervaluation)",
                "section_number": "Section 47-A",
                "page_number": None,
                "language": "English",
                "effective_from": "1968-04-01",
                "text": "Section 47-A (Tamil Nadu Amendment) - Instruments of conveyance etc., undervalued how to be dealt with: If the Registering Officer has reason to believe that the market value of the property which is the subject matter of conveyance, exchange, gift, release of benami right or settlement has not been truly set forth in the instrument, he may, after registering such instrument, refer the same to the Collector for determination of the market value and proper duty payable.",
            },
        ],
    },
    {
        "title": "Specific Relief Act, 1963 (Act No. 47 of 1963)",
        "act_name": "Specific Relief Act, 1963",
        "jurisdiction": "Central",
        "category": "Act",
        "source_url": "https://www.indiacode.nic.in/handle/123456789/1583",
        "official_publisher": "India Code",
        "publication_date": "1963-12-13",
        "commencement_date": "1964-03-01",
        "effective_from": "1964-03-01",
        "effective_to": None,
        "amendment_history": "Amended by Specific Relief (Amendment) Act, 2018 (w.e.f. 01-10-2018).",
        "legal_status": "ENACTED_OPERATIVE",
        "verification_status": "NEEDS_REVIEW",
        "amendments": [],
        "provisions": [
            {
                "chapter": "Chapter V - Cancellation of Instruments",
                "section_number": "Section 31",
                "page_number": None,
                "language": "English",
                "effective_from": "1964-03-01",
                "text": "Section 31 - When cancellation may be ordered: Any person against whom a written instrument is void or voidable, and who has reasonable apprehension that such instrument, if left outstanding may cause him serious injury, may sue to have it adjudged void or voidable; and the court may, in its discretion, so adjudge it and order it to be delivered up and cancelled.",
            },
            {
                "chapter": "Chapter VI - Declaratory Decrees",
                "section_number": "Section 34",
                "page_number": None,
                "language": "English",
                "effective_from": "1964-03-01",
                "text": "Section 34 - Discretion of court as to declaration of status or right: Any person entitled to any legal character, or to any right as to any property, may institute a suit against any person denying, or interested to deny, his title to such character or right, and the court may in its discretion make therein a declaration that he is so entitled.",
            },
        ],
    },
    {
        "title": "Limitation Act, 1963 (Act No. 36 of 1963)",
        "act_name": "Limitation Act, 1963",
        "jurisdiction": "Central",
        "category": "Act",
        "source_url": "https://www.indiacode.nic.in/handle/123456789/1565",
        "official_publisher": "India Code",
        "publication_date": "1963-10-05",
        "commencement_date": "1964-01-01",
        "effective_from": "1964-01-01",
        "effective_to": None,
        "amendment_history": "Schedule Articles governing suits relating to immovable property.",
        "legal_status": "ENACTED_OPERATIVE",
        "verification_status": "NEEDS_REVIEW",
        "amendments": [],
        "provisions": [
            {
                "chapter": "The Schedule - Suits Relating to Immovable Property",
                "section_number": "Article 65",
                "page_number": None,
                "language": "English",
                "effective_from": "1964-01-01",
                "text": "Article 65 - For possession of immovable property or any interest therein based on title: Limitation period is twelve (12) years from when the possession of the defendant becomes adverse to the plaintiff.",
            },
            {
                "chapter": "The Schedule - Suits Relating to Decrees and Instruments",
                "section_number": "Article 59",
                "page_number": None,
                "language": "English",
                "effective_from": "1964-01-01",
                "text": "Article 59 - To cancel or set aside an instrument or decree or for the rescission of a contract: Limitation period is three (3) years from when the facts entitling the plaintiff to have the instrument or decree cancelled or set aside or the contract rescinded first become known to him.",
            },
        ],
    },
    {
        "title": "Hindu Succession Act, 1956 (Act No. 30 of 1956)",
        "act_name": "Hindu Succession Act, 1956",
        "jurisdiction": "Central",
        "category": "Act",
        "source_url": "https://www.indiacode.nic.in/handle/123456789/1713",
        "official_publisher": "India Code",
        "publication_date": "1956-06-17",
        "commencement_date": "1956-06-17",
        "effective_from": "1956-06-17",
        "effective_to": None,
        "amendment_history": "Hindu Succession (Amendment) Act, 2005 (w.e.f. 2005-09-09); Vineeta Sharma v. Rakesh Sharma (2020).",
        "legal_status": "ENACTED_OPERATIVE",
        "verification_status": "NEEDS_REVIEW",
        "amendments": [
            {
                "amendment_reference": "Hindu Succession (Amendment) Act, 2005 (Act 39 of 2005)",
                "publication_date": "2005-09-05",
                "commencement_date": "2005-09-09",
                "affected_sections": "Section 6",
                "description": "Conferred equal coparcenary rights by birth on daughters in Mitakshara joint family property, subject to dispositions/partitions registered prior to 20-12-2004.",
            }
        ],
        "provisions": [
            {
                "chapter": "Chapter II - Intestate Succession",
                "section_number": "Section 6",
                "page_number": None,
                "language": "English",
                "effective_from": "2005-09-09",
                "text": "Section 6 (as substituted by Amendment Act 39 of 2005, w.e.f. 09-09-2005) - Devolution of interest in coparcenary property: On and from the commencement of the Hindu Succession (Amendment) Act, 2005, in a Joint Hindu family governed by the Mitakshara law, the daughter of a coparcener shall by birth become a coparcener in her own right in the same manner as the son.",
            },
            {
                "chapter": "Chapter II - Intestate Succession",
                "section_number": "Section 8",
                "page_number": None,
                "language": "English",
                "effective_from": "1956-06-17",
                "text": "Section 8 - General rules of succession in the case of males: The property of a male Hindu dying intestate shall devolve firstly upon the heirs specified in Class I of the Schedule.",
            },
        ],
    },
    {
        "title": "Real Estate (Regulation and Development) Act, 2016 (RERA)",
        "act_name": "Real Estate (Regulation and Development) Act, 2016",
        "jurisdiction": "Central",
        "category": "Act",
        "source_url": "https://www.indiacode.nic.in/handle/123456789/2158",
        "official_publisher": "India Code / TNRERA",
        "publication_date": "2016-03-26",
        "commencement_date": "2017-05-01",
        "effective_from": "2017-05-01",
        "effective_to": None,
        "amendment_history": "Tamil Nadu RERA Rules, 2017 notified on 22-06-2017.",
        "legal_status": "ENACTED_OPERATIVE",
        "verification_status": "NEEDS_REVIEW",
        "amendments": [],
        "provisions": [
            {
                "chapter": "Chapter II - Registration of Real Estate Project",
                "section_number": "Section 3",
                "page_number": None,
                "language": "English",
                "effective_from": "2017-05-01",
                "text": "Section 3 (RERA 2016, effective 01-05-2017) - Prior registration of real estate project with Real Estate Regulatory Authority is mandatory for qualifying projects (>500 sq.m or >8 apartments) before advertising, marketing, booking, selling or offering for sale.",
            },
            {
                "chapter": "Chapter III - Functions and Duties of Promoter",
                "section_number": "Section 13",
                "page_number": None,
                "language": "English",
                "effective_from": "2017-05-01",
                "text": "Section 13 (RERA 2016, effective 01-05-2017) - No deposit or advance to be taken by promoter without first entering into agreement for sale: A promoter shall not accept a sum more than ten per cent of the cost of the apartment, plot, or building as an advance payment or an application fee without first entering into a written agreement for sale and registering the said agreement.",
            },
        ],
    },
    # -------------------------------------------------------------------------
    # TAMIL NADU LEGISLATION, RULES & GOs
    # -------------------------------------------------------------------------
    {
        "title": "Tamil Nadu Patta Pass Book Act, 1983 (Tamil Nadu Act 4 of 1986)",
        "act_name": "Tamil Nadu Patta Pass Book Act, 1983",
        "jurisdiction": "Tamil Nadu",
        "category": "Act",
        "source_url": "https://www.indiacode.nic.in/handle/123456789/13158",
        "official_publisher": "Tamil Nadu Revenue Department / Fort St. George Gazette (Official PDF ingestion pending)",
        "publication_date": "1986-01-29",
        "commencement_date": "1987-07-01",
        "effective_from": "1987-07-01",
        "effective_to": None,
        "amendment_history": "Enacted as Tamil Nadu Act 4 of 1986. Section 2(4) excludes house-sites from 'land', while Section 23 extends the Act mutatis mutandis to house-sites.",
        "legal_status": "ENACTED_OPERATIVE",
        "verification_status": "NEEDS_REVIEW",
        "amendments": [],
        "provisions": [
            {
                "chapter": "Chapter I - Preliminary",
                "section_number": "Section 2(4)",
                "page_number": None,
                "language": "English",
                "effective_from": "1987-07-01",
                "text": "Section 2(4) - 'land' means agricultural land, that is to say, land which is used or is capable of being used for agricultural purposes or purposes subservient thereto and is assessed to land revenue in the State, and includes horticultural land, forest land, garden land and plantations, but does not include house-site.",
            },
            {
                "chapter": "Chapter II - Issue of Patta Pass Book",
                "section_number": "Section 3",
                "page_number": None,
                "language": "English",
                "effective_from": "1987-07-01",
                "text": "Section 3 - Issue of patta pass book: The Tahsildar shall issue a patta pass book to every owner in respect of land owned by him, after giving reasonable opportunity to interested persons to make representations.",
            },
            {
                "chapter": "Chapter II - Presumption",
                "section_number": "Section 4",
                "page_number": None,
                "language": "English",
                "effective_from": "1987-07-01",
                "text": "Section 4 - Presumption of correctness of entries in the patta pass book: The entries in the patta pass book and the certified copies of entries in the patta pass book shall be presumed to be true and correct until the contrary is proved or a new entry is lawfully substituted therefor.",
            },
            {
                "chapter": "Chapter II - Prima Facie Evidence",
                "section_number": "Section 6",
                "page_number": None,
                "language": "English",
                "effective_from": "1987-07-01",
                "text": "Section 6 - Entries in the patta pass book to be prima facie evidence of title: The entries in the patta pass book issued by the Tahsildar under section 3 shall be prima facie evidence of the title of the person in whose name the patta pass book has been issued to the parcels of land described in the patta pass book.",
            },
            {
                "chapter": "Chapter II - Modification of Entries",
                "section_number": "Section 10",
                "page_number": None,
                "language": "English",
                "effective_from": "1987-07-01",
                "text": "Section 10 - Modification of entries in the patta pass book: Where any person claims modification of an entry in the patta pass book by reason of transfer of ownership, death, or any other subsequent change, the Tahsildar may modify the entry after giving reasonable opportunity to the parties concerned.",
            },
            {
                "chapter": "Chapter III - Bar of Suits",
                "section_number": "Section 14",
                "page_number": None,
                "language": "English",
                "effective_from": "1987-07-01",
                "text": "Section 14 - Bar of suits: No suit shall lie against the Government or any officer for anything done under this Act; provided that if any person is aggrieved as to any right of which he is in possession by an entry made in the patta pass book, he may institute a suit against any person denying or interested to deny his title to such right for a declaration under Chapter VI of the Specific Relief Act, 1963.",
            },
            {
                "chapter": "Chapter IV - Miscellaneous (House Sites)",
                "section_number": "Section 23",
                "page_number": None,
                "language": "English",
                "effective_from": "1987-07-01",
                "text": "Section 23 - Issue of patta pass book for house site: (1) The Tahsildar shall issue a patta pass book to every owner in respect of the house site owned by him. (2) Save as otherwise provided in this Act, the provisions of this Act and the rules made thereunder shall, so far as may be, apply in relation to the issue of a patta pass book for a house site as they apply in relation to the issue of a patta pass book for land. Explanation/Definitions: 'house-site' means a plot of land held for building purposes, whether any building is actually erected thereupon or not, but does not include agricultural land under section 2(4); 'owner' means any person holding a house-site severally, jointly or in common, excluding a mortgagee, lessee or tenant.",
            },
            {
                "chapter": "Tamil Revenue Provision - Patta (பட்டா)",
                "section_number": "Section 3 (Tamil)",
                "page_number": None,
                "language": "Tamil",
                "effective_from": "1987-07-01",
                "text": "தமிழ்நாடு பட்டா பாஸ் புத்தகச் சட்டம், 1983 - பிரிவு 3 மற்றும் பிரிவு 10: நில உரிமையாளருக்கு வட்டாட்சியர் பட்டா பாஸ் புத்தகம் வழங்குவார். பட்டா என்பது வருவாய் துறை ஆவணம் மட்டுமே; இது முழுமையான சட்டப்பூர்வ உரிமைச் சான்று (conclusive title) அல்ல.",
            },
        ],
    },
    {
        "title": "Tamil Nadu Patta Pass Book Rules, 1987",
        "act_name": "Tamil Nadu Patta Pass Book Rules, 1987",
        "jurisdiction": "Tamil Nadu",
        "category": "Rules",
        "source_url": "https://eservices.tn.gov.in",  # Generic portal homepage
        "official_publisher": "Tamil Nadu Revenue Department",
        "publication_date": "1987-06-15",
        "commencement_date": "1987-07-01",
        "effective_from": "1987-07-01",
        "effective_to": None,
        "amendment_history": "Generic portal URL only; verbatim Gazette text pending ingestion.",
        "legal_status": "ENACTED_OPERATIVE",
        "verification_status": "UNVERIFIED",
        "amendments": [],
        "provisions": [
            {
                "chapter": "Rules & Forms",
                "rule_number": "Rule 4",
                "page_number": None,
                "language": "English",
                "effective_from": "1987-07-01",
                "text": "Rule 4 - Procedure on receipt of application for issue or modification of Patta Pass Book: Tahsildar verifies survey number, subdivision number, extent, land classification, and tax assessment against village revenue accounts.",
            }
        ],
    },
    {
        "title": "Tamil Nadu Town and Country Planning Act, 1971 (TN Act 35 of 1972)",
        "act_name": "Tamil Nadu Town and Country Planning Act, 1971",
        "jurisdiction": "Tamil Nadu",
        "category": "Act",
        "source_url": "https://www.tn.gov.in",  # Generic govt homepage
        "official_publisher": "Housing and Urban Development Department, Govt. of Tamil Nadu",
        "publication_date": "1972-01-01",
        "commencement_date": "1974-01-01",
        "effective_from": "1974-01-01",
        "effective_to": None,
        "amendment_history": "Generic govt homepage URL only; verbatim Act PDF pending ingestion.",
        "legal_status": "ENACTED_OPERATIVE",
        "verification_status": "UNVERIFIED",
        "amendments": [],
        "provisions": [
            {
                "chapter": "Chapter VI - Control of Development and Use of Land",
                "section_number": "Section 49",
                "page_number": None,
                "language": "English",
                "effective_from": "1974-01-01",
                "text": "Section 49 - Application for permission: Any person not being a State Government or Central Government or local authority intending to carry out any development on any land or building shall make an application in writing to the appropriate planning authority for permission.",
            }
        ],
    },
    {
        "title": "Tamil Nadu Combined Development and Building Rules, 2019 (TNCDBR)",
        "act_name": "Tamil Nadu Combined Development and Building Rules, 2019",
        "jurisdiction": "Tamil Nadu",
        "category": "Rules",
        "source_url": "https://www.tn.gov.in",  # Generic govt homepage
        "official_publisher": "Tamil Nadu Government Gazette (G.O. Ms. No. 18 MA&WS Dept)",
        "publication_date": "2019-02-04",
        "commencement_date": "2019-02-04",
        "effective_from": "2019-02-04",
        "effective_to": None,
        "amendment_history": "G.O. Ms. No. 18 dated 04-02-2019; generic govt homepage URL only, verbatim Gazette PDF pending ingestion.",
        "legal_status": "ENACTED_OPERATIVE",
        "verification_status": "UNVERIFIED",
        "amendments": [],
        "provisions": [
            {
                "chapter": "Part II - Manner of Obtaining Permission",
                "rule_number": "Rule 4",
                "page_number": None,
                "language": "English",
                "effective_from": "2019-02-04",
                "text": "Rule 4 (TNCDBR 2019, effective 04-02-2019) - Written planning permission and building permit are required for subdivision/layout and construction, along with documentary proof of ownership and survey sketch.",
            }
        ],
    },
    {
        "title": "Tamil Nadu Registration Rules, 1949 (incl. Rule 55 & Rule 55A; TN Act 1 of 2026 Sec. 34-C history)",
        "act_name": "Tamil Nadu Registration Rules",
        "jurisdiction": "Tamil Nadu",
        "category": "Rules",
        "source_url": "https://www.tnreginet.gov.in",  # Generic portal homepage
        "official_publisher": "Tamil Nadu Registration Department",
        "publication_date": "1949-01-01",
        "commencement_date": "1949-01-01",
        "effective_from": "1949-01-01",
        "effective_to": None,
        "amendment_history": (
            "1) G.O. Ms. No. 129 dated 05-09-2022 inserted Rule 55A. "
            "2) Supreme Court in K. Gopi v. The Sub-Registrar & Ors. (Civil Appeal No. 3954 of 2025; 2025 INSC 462 / 2025 SCC OnLine SC 740, decided 07-04-2025) declared Rule 55A(i) ultra vires the Registration Act, 1908. "
            "3) Registration (Tamil Nadu Amendment) Act, 2026 (TN Act 1 of 2026, Gazette 23-01-2026) inserted Section 34-C; subsequently struck down by Madras High Court in M/s. Dugars v. State of Tamil Nadu on 23-06-2026."
        ),
        "legal_status": "AMENDED",
        "verification_status": "OUTDATED",
        "amendments": [
            {
                "amendment_reference": "G.O. Ms. No. 129, Commercial Taxes and Registration (J2) Dept (Rule 55A)",
                "publication_date": "2022-09-05",
                "commencement_date": "2022-09-05",
                "affected_sections": "Rule 55A",
                "description": (
                    "Inserted Rule 55A on 05-09-2022 requiring production of previous original title deed and EC. "
                    "Struck down as ultra vires in K. Gopi v. The Sub-Registrar & Ors., Civil Appeal No. 3954 of 2025 "
                    "(2025 INSC 462 / 2025 SCC OnLine SC 740, decided 2025-04-07)."
                ),
            },
            {
                "amendment_reference": "Registration (Tamil Nadu Amendment) Act, 2026 (Tamil Nadu Act 1 of 2026 - Section 34-C)",
                "publication_date": "2026-01-23",
                "commencement_date": "2026-01-23",
                "affected_sections": "Section 34-C (Registration Act, 1908 - TN)",
                "description": (
                    "Enacted to give primary statutory backing to original-document & EC production (following K. Gopi). "
                    "Assented 2026-01-09, Gazette 2026-01-23. Subsequently struck down as unconstitutional/ultra vires "
                    "by Madras High Court (Madurai Bench) in M/s. Dugars v. State of Tamil Nadu on 2026-06-23."
                ),
            },
        ],
        "provisions": [
            {
                "chapter": "Presentation & Enquiry",
                "rule_number": "Rule 55",
                "page_number": None,
                "language": "English",
                "effective_from": "1949-01-01",
                "text": "Rule 55 - Registering officers are not concerned with the validity of documents brought for registration beyond statutory grounds; registration of a document does not confer valid title if the executant lacked title.",
            },
            {
                "chapter": "Verification Before Registration (STRUCK DOWN / OUTDATED)",
                "rule_number": "Rule 55A",
                "page_number": None,
                "language": "English",
                "effective_from": "2022-09-05",
                "effective_to": "2025-04-07",
                "text": "Rule 55A (inserted via G.O. Ms. No. 129 dated 2022-09-05): Required production of previous original title deed and EC before registration. Declared ultra vires the Registration Act, 1908 by the Supreme Court in K. Gopi v. The Sub-Registrar & Ors. (Civil Appeal No. 3954 of 2025; 2025 INSC 462 / 2025 SCC OnLine SC 740, decided 2025-04-07). Does NOT apply to deeds executed prior to 2022-09-05 (e.g., 2022-06-03).",
            },
        ],
    },
    {
        "title": "Tamil Nadu Revenue Standing Orders (RSO 31 - Transfer of Registry)",
        "act_name": "Tamil Nadu Revenue Standing Orders",
        "jurisdiction": "Tamil Nadu",
        "category": "Government Order",
        "source_url": "https://www.tn.gov.in",  # Generic govt homepage
        "official_publisher": "Commissioner of Revenue Administration, Govt. of Tamil Nadu",
        "publication_date": "1990-01-01",
        "commencement_date": "1990-01-01",
        "effective_from": "1990-01-01",
        "effective_to": None,
        "amendment_history": "Generic govt homepage URL only; verbatim RSO PDF pending ingestion.",
        "legal_status": "ENACTED_OPERATIVE",
        "verification_status": "UNVERIFIED",
        "amendments": [],
        "provisions": [
            {
                "chapter": "Standing Order 31 - Transfer of Registry",
                "rule_number": "RSO 31",
                "page_number": None,
                "language": "English",
                "effective_from": "1990-01-01",
                "text": "RSO 31 - Transfer of Registry (Patta Mutation): Governs transfer of registry in village revenue accounts upon voluntary transfer, succession, or court decree. Revenue registry facilitates land revenue collection and does not adjudicate civil title.",
            }
        ],
    },
]


class LegalSourceRegistry:
    """Manages seeding, auditing, querying, verification, and flagging of the Legal Source Registry."""

    @classmethod
    def ensure_registry_seeded(cls, refresh_existing: bool = False) -> int:
        """
        Idempotently seed the Central & Tamil Nadu legal source registry.
        If `refresh_existing=True`, updates the 13 seeded sources/chunks/amendments in place
        to apply audit corrections without deleting user-uploaded sources or research history.
        """
        changed_sources = 0
        with get_db_session() as session:
            existing_by_act = {s.act_name: s for s in session.query(LegalSource).all()}
            for item in DEFAULT_LEGAL_REGISTRY:
                existing = existing_by_act.get(item["act_name"])
                if existing and not refresh_existing:
                    continue

                if existing and refresh_existing:
                    src = existing
                    src.title = item["title"]
                    src.source_url = item["source_url"]
                    src.official_publisher = item["official_publisher"]
                    src.effective_from = item["effective_from"]
                    src.effective_to = item["effective_to"]
                    src.amendment_history = item["amendment_history"]
                    src.legal_status = item["legal_status"]
                    src.verification_status = item["verification_status"]
                    src.last_verified_at = None
                    src.updated_at = utc_now()
                    session.query(LegalAmendment).filter_by(source_id=src.source_id).delete()
                    session.query(LegalChunk).filter_by(source_id=src.source_id).delete()
                    session.flush()
                else:
                    src = LegalSource(
                        title=item["title"],
                        act_name=item["act_name"],
                        jurisdiction=item["jurisdiction"],
                        category=item["category"],
                        source_url=item["source_url"],
                        official_publisher=item["official_publisher"],
                        publication_date=item["publication_date"],
                        commencement_date=item["commencement_date"],
                        effective_from=item["effective_from"],
                        effective_to=item["effective_to"],
                        amendment_history=item["amendment_history"],
                        legal_status=item["legal_status"],
                        verification_status=item["verification_status"],
                        document_version="1.0",
                        ingestion_status="INDEXED",
                        last_verified_at=None,
                        created_at=utc_now(),
                        updated_at=utc_now(),
                    )
                    session.add(src)
                    session.flush()

                for am in item.get("amendments", []):
                    session.add(LegalAmendment(
                        source_id=src.source_id,
                        amendment_reference=am["amendment_reference"],
                        publication_date=am.get("publication_date"),
                        commencement_date=am.get("commencement_date"),
                        affected_sections=am.get("affected_sections"),
                        description=am["description"],
                        official_url=item["source_url"],
                        legal_status=item["legal_status"],
                        verification_status=item["verification_status"],
                        created_at=utc_now(),
                    ))

                for prov in item.get("provisions", []):
                    sec = prov.get("section_number")
                    rul = prov.get("rule_number")
                    hierarchy = f"{item['act_name']} > {prov.get('chapter', '')} > {sec or rul or ''}".strip(" >")
                    session.add(LegalChunk(
                        source_id=src.source_id,
                        act_name=item["act_name"],
                        chapter=prov.get("chapter"),
                        section_number=sec,
                        rule_number=rul,
                        hierarchy_path=hierarchy,
                        page_number=prov.get("page_number"),
                        extracted_text=prov["text"],
                        language=prov.get("language", "English"),
                        effective_from=prov.get("effective_from") or item["effective_from"],
                        effective_to=prov.get("effective_to") or item["effective_to"],
                        created_at=utc_now(),
                    ))
                changed_sources += 1

            session.commit()

        if changed_sources > 0 or LegalVectorStore.get_collection().count() == 0:
            LegalVectorStore.sync_all_from_db()
            logger.info(f"Legal Source Registry synced ({changed_sources} sources updated/added).")
        return changed_sources
