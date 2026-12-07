"""Single source of truth for the product-category taxonomy.

Both codebook prompts, the labelling UI and the scorer read from here, so the
three can never drift apart. Order matters: it is the order shown in the dropdown
and the order used when generating the codebook text.
"""

# (name, description) - description goes into the codebook the model reads.
CATEGORIES: list[tuple[str, str]] = [
    # --- consumer goods -------------------------------------------------
    ("cosmetics",          "make-up, colour cosmetics"),
    ("skincare",           "creams, cleansers, suncare"),
    ("slimming",           "weight-loss, body-shaping, diet"),
    ("haircare",           "shampoo, styling, salon hair products"),
    ("fragrance",          "perfume, aftershave, scented products"),
    ("clothing",           "apparel, fashion retail, uniform supply"),
    ("footwear",           "shoes, trainers, boots"),
    ("jewellery_watches",  "fine and fashion jewellery, watches"),
    ("accessories_bags",   "handbags, luggage, eyewear, small leather goods"),
    ("food_beverage",      "groceries, bakery, snacks, soft drinks, packaged food"),
    ("alcohol",            "beer, wine, spirits, licensed bar"),
    ("tobacco_vape",       "cigarettes, heated tobacco, vapes"),
    ("restaurants_cafes",  "dining, takeaways, coffee shops, catering"),
    ("household_goods",    "cleaning products, laundry, kitchen consumables"),
    ("home_furniture",     "furniture, bedding, flooring, homeware, DIY supplies"),
    ("appliances",         "white goods, small kitchen appliances"),
    ("technology",         "phones, computers, audio, software, AI services"),
    ("telecom",            "mobile and broadband plans"),
    ("sporting_goods",     "equipment: bikes, weights, rackets, outdoor, hunting, fishing"),
    ("retail_service",     "department stores, supermarkets, general merchandise"),

    # --- commercial services -------------------------------------------
    ("automotive",         "cars, tyres, parts, dealership, car wash, auto body"),
    ("home_trades",        "plumbing, HVAC, septic, wells, roofing, electrical, "
                           "painting, drywall, concrete, excavation, general building"),
    ("landscaping_grounds", "tree surgery, lawn care, landscaping, nursery, garden centre"),
    ("cleaning_pest",      "cleaning services, laundry, pest control, wildlife removal, junk removal"),
    ("salon_beauty",       "hair salon, barber, nails, spa, tanning, massage"),
    ("funeral_memorial",   "funeral homes, cremation, monuments, headstones, memorials"),
    ("storage_moving",     "self-storage, mini storage, sheds, moving, haulage"),
    ("professional_services", "lawyers, accountants, tax, bookkeeping, insurance agents, "
                              "notaries, business consultants"),
    ("childcare_education", "daycare, preschool, tutoring, driving school, private courses"),
    ("healthcare_medical", "clinics, dental, optical, chiropractic, hospitals, home care, senior care"),
    ("pharma_supplements", "medicines, vitamins, health supplements"),
    ("fitness_gym",        "gyms, health clubs, personal training, yoga/pilates studios"),
    ("sportswear",         "athletic apparel, trainers, activewear"),
    ("travel",             "airlines, hotels, destinations, tourism, holiday lets"),
    ("hospitality_leisure", "venues, gaming, events, entertainment, bowling, cinema"),
    ("property",           "homes for sale, estate agents, rentals, apartments"),
    ("real_estate_dev",    "new-build developments, sales launches, land"),
    ("finance_insurance",  "banks, loans, credit unions, insurance companies, mortgages"),

    # --- institutions, notices, civic ----------------------------------
    ("legal_notice",       "foreclosure, probate, notice of hearing, ordinance, "
                           "summons, creditor notice, public auction by court order"),
    ("local_government",   "township, city, county, village, board, commission, planning, "
                           "sheriff, parks, public works, senior services, transport authority"),
    ("public_school",      "school district, public school, community college, board of education"),
    ("political_campaign", "candidates, ballot measures, vote-for appeals, party committees"),
    ("religion_church",    "churches, parishes, ministries, faith events, missions"),
    ("nonprofit_charity",  "foundations, charities, food banks, service clubs, fundraising appeals"),

    # --- media, trade, misc --------------------------------------------
    ("media_publishing",   "newspapers, books, magazines, publishers, radio, directories, "
                           "the publication advertising itself"),
    ("employment_recruitment", "now hiring, help wanted, job fairs, recruitment"),
    ("auction_house",      "auctioneers, estate sales, liquidation sales"),
    ("signage_printing",   "signs, banners, printing, embroidery, promotional goods"),
    ("antiques_collectibles", "antiques, collectibles, second-hand, pawn"),
    ("fuel_propane",       "petroleum, propane, heating oil, fuel distribution"),
    ("other",              "use only when nothing above fits"),
]

NAMES: list[str] = [c[0] for c in CATEGORIES]

# broad groupings, for reporting rather than coding
GROUPS = {
    "goods": NAMES[0:20],
    "services": NAMES[20:37],
    "civic": NAMES[37:43],
    "media_misc": NAMES[43:],
}


def codebook_block(indent: str = "  ") -> str:
    """Render the category list for a codebook prompt."""
    width = max(len(n) for n in NAMES) + 2
    quote = '"'
    lines = []
    for name, desc in CATEGORIES:
        token = f"{quote}{name}{quote}"
        if len(token) + len(indent) <= width:
            lines.append(f"{indent}{token.ljust(width)}{desc}")
        else:
            lines.append(f"{indent}{token}\n{indent}{' ' * width}{desc}")
    return "\n".join(lines)


def group_of(name: str) -> str:
    for g, members in GROUPS.items():
        if name in members:
            return g
    return "unknown"
