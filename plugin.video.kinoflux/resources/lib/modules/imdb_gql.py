from dataclasses import dataclass


@dataclass
class QuerySha256s:
    main_search: str = (
        "7c0508218484ee76bd8babc4c340751ec18e08e5eaf8ee691510ff188b80fb85"  # IMDb Android MainSearchQuery persisted hash
    )
    title_hero_videos: str = (
        "3fe5b0c88a38ee73547e0dd8669b2384bab91d8d24ca974038eb5a66b658b1e2"  # IMDb TitleHeroVideosAndImagesQuery persisted hash
    )


advanced_title_search = """query AdvancedTitleSearch($first: Int!, $after: String, $titleTypeConstraint: TitleTypeSearchConstraint, $genreConstraint: GenreSearchConstraint, $certificateConstraint: CertificateSearchConstraint, $userRatingsConstraint: UserRatingsSearchConstraint, $creditedCompanyConstraint: CreditedCompanySearchConstraint, $sortBy: AdvancedTitleSearchSortBy!, $sortOrder: SortOrder!, $releaseDateConstraint: ReleaseDateSearchConstraint, $awardConstraint: AwardSearchConstraint, $rankedTitleListConstraint: RankedTitleListSearchConstraint, $creditedNameConstraint: CreditedNameConstraint, $inTheatersConstraint: InTheatersSearchConstraint, $keywordConstraint: KeywordSearchConstraint, $languageConstraint: LanguageSearchConstraint) {
  advancedTitleSearch(
    first: $first
    after: $after
    constraints: {titleTypeConstraint: $titleTypeConstraint, genreConstraint: $genreConstraint, certificateConstraint: $certificateConstraint, userRatingsConstraint: $userRatingsConstraint, creditedCompanyConstraint: $creditedCompanyConstraint, releaseDateConstraint: $releaseDateConstraint, awardConstraint: $awardConstraint, rankedTitleListConstraint: $rankedTitleListConstraint, creditedNameConstraint: $creditedNameConstraint, inTheatersConstraint: $inTheatersConstraint, keywordConstraint: $keywordConstraint, languageConstraint: $languageConstraint}
    sort: {sortBy: $sortBy, sortOrder: $sortOrder}
  ) {
    total
    pageInfo {
      hasPreviousPage
      hasNextPage
      startCursor
      endCursor
    }
    edges {
      node {
        title {
          ...TitleListItemMetadata
        }
      }
    }
  }
}

fragment TitleListItemMetadata on Title {
  ...BaseTitleCard
  plot {
    plotText {
      plainText
    }
  }
}

fragment BaseTitleCard on Title {
  id
  titleText {
    text
  }
  originalTitleText {
    text
  }
  primaryImage {
    url
  }
  releaseYear {
    year
  }
  ratingsSummary {
    aggregateRating
    voteCount
  }
  runtime {
    seconds
  }
  certificate {
    rating
  }
  titleGenres {
    genres(limit: 3) {
      genre {
        text
      }
    }
  }
  directors: credits(first: 5, filter: {categories: ["director"]}) {
    edges {
      node {
        name {
          nameText {
            text
          }
        }
      }
    }
  }
  writers: credits(first: 5, filter: {categories: ["writer"]}) {
    edges {
      node {
        name {
          nameText {
            text
          }
        }
      }
    }
  }
  cast: credits(first: 10, filter: {categories: ["actor", "actress"]}) {
    edges {
      node {
        ... on Cast {
          name {
            nameText {
              text
            }
            primaryImage {
              url
            }
          }
          characters {
            name
          }
        }
      }
    }
  }
}"""

advanced_name_search = """query AdvancedNameSearch($first: Int!, $after: String, $sortBy: AdvancedNameSearchSortBy!, $sortOrder: SortOrder!, $nameTextConstraint: NameTextSearchConstraint, $genderIdentityConstraint: GenderIdentitySearchConstraint) {
  advancedNameSearch(
    first: $first
    after: $after
    constraints: {nameTextConstraint: $nameTextConstraint, genderIdentityConstraint: $genderIdentityConstraint}
    sort: {sortBy: $sortBy, sortOrder: $sortOrder}
  ) {
    total
    pageInfo {
      hasPreviousPage
      hasNextPage
      startCursor
      endCursor
    }
    edges {
      node {
        name {
          ...NameListItemMetadata
        }
      }
    }
  }
}

fragment NameListItemMetadata on Name {
  id
  primaryImage {
    url
  }
  nameText {
    text
  }
}"""


main_search = """query MainSearchQuery($first: Int!, $after: String, $options: MainSearchOptions!, $knownForLimit: Int!, $creditedRoleLimit: Int! = 3 ) { mainSearch(first: $first, after: $after, options: $options) { edges { node { entity { __typename ... on Title { __typename ...TitleBase episodes { episodes(first: 0) { total } } series { __typename series { __typename ...TitleBase } ...DisplayableEpisodeNumberFragment } principalCreditsV2(filter: { mode: "TOP_CAST" } ) { credits(limit: 3) { name { __typename ...NameBase } } } } ... on Name { __typename ...NameBase ...NameKnownForV2Fragment } ... on Interest { __typename ...Interest } ... on Company { __typename ...CompanyBase } } } } } }  fragment TitleTextDataFragment on Title { ignoreUseGetUserPreferredTitleTxt: titleText { text isOriginalTitle } ignoreUseGetUserPreferredTitleOrig: originalTitleText { text isOriginalTitle } }  fragment YearRangeFragment on YearRange { startYear: year endYear }  fragment TitleReleaseDate on ReleaseDate { month day year country { id text } attributes { id text } displayableProperty { qualifiersInMarkdownList { expandedMarkdown } } }  fragment LocalizedWideReleaseDateFragment on Title { releaseDate { __typename ...TitleReleaseDate } }  fragment TitleTypeFragment on TitleType { id text categories { id text value } canHaveEpisodes isEpisode isSeries displayableProperty { value { plainText } } }  fragment ImageBase on Image { id url height width createdOn { date } }  fragment TitleBase on Title { __typename id ...TitleTextDataFragment releaseYear { __typename ...YearRangeFragment } ...LocalizedWideReleaseDateFragment titleType { __typename ...TitleTypeFragment } primaryImage { __typename ...ImageBase } }  fragment DisplayableEpisodeNumberFragment on Series { displayableEpisodeNumber { displayableSeason { text } episodeNumber { text } } }  fragment NameBase on Name { id nameText { text } primaryImage { __typename ...ImageBase } }  fragment TitleProductionStatus on ProductionStatusDetails { announcements { comment { text } date } currentProductionStage { id text } productionStatusHistory { comment { text } date status { id text } } }  fragment EpisodeCreditsFragment on EpisodeCreditConnection { total yearRange { __typename ...YearRangeFragment } }  fragment CreditCategoryFragment on CreditedRole { category { id categoryId text } }  fragment NameCreditV2Fragment on CreditV2 { title { __typename ...TitleBase ratingsSummary { aggregateRating } productionStatus { __typename ...TitleProductionStatus } } episodeCredits(first: 0) { __typename ...EpisodeCreditsFragment } creditedRoles(first: $creditedRoleLimit) { edges { node { __typename text attributes { text } ...CreditCategoryFragment episodeCredits(first: 0) { __typename ...EpisodeCreditsFragment } characters(first: 3) { total edges { node { name } } } } } } }  fragment KnownForV2Fragment on KnownForV2 { credits { __typename ...NameCreditV2Fragment } }  fragment NameKnownForV2Fragment on Name { knownForV2(limit: $knownForLimit, modePreset: KNOWN_FOR_WITH_CATEGORY_AGGREGATION) { __typename ...KnownForV2Fragment } }  fragment ImageFull on Image { __typename ...ImageBase type caption { plainText } copyright createdBy source { text attributionUrl banner { imageUrl url width height attributionUrl } } names { __typename ...NameBase akas(first: 25) { edges { node { text } } } } titles { __typename ...TitleBase } countries { id text } languages { id text } }  fragment LocalizedDisplayableConcept on LocalizedDisplayableConcept { id text }  fragment InterestCategory on InterestCategory { id text }  fragment Interest on Interest { id primaryImage { __typename ...ImageFull } description { value { plainText } } primaryText { __typename ...LocalizedDisplayableConcept } secondaryText { __typename ...LocalizedDisplayableConcept } category { __typename ...InterestCategory } }  fragment ContactDetails on ContactDetails { emailAddress faxNumber { value } phoneNumbers { value } website { label url } }  fragment CompanyContactDetails on CompanyContactDetails { __typename ...ContactDetails physicalAddress { text } }  fragment CompanyBranch on CompanyBranch { id name { value } directContact { __typename ...CompanyContactDetails } }  fragment CompanyBase on Company { id companyText { text } companyTypes { id text } branches(first: 1) { edges { node { __typename ...CompanyBranch } } } primaryImage { __typename ...ImageBase } }"""


title_hero_videos = """query TitleHeroVideosAndImagesQuery($tConst: ID!) { title(id: $tConst) { __typename ...TitleBase primaryVideos(first: 2) { edges { node { __typename ...VideoBaseFragment } } } images(first: 10) { edges { node { __typename ...ImageBase } } } } }  fragment TitleTextDataFragment on Title { ignoreUseGetUserPreferredTitleTxt: titleText { text isOriginalTitle } ignoreUseGetUserPreferredTitleOrig: originalTitleText { text isOriginalTitle } }  fragment YearRangeFragment on YearRange { startYear: year endYear }  fragment TitleReleaseDate on ReleaseDate { month day year country { id text } attributes { id text } displayableProperty { qualifiersInMarkdownList { expandedMarkdown } } }  fragment LocalizedWideReleaseDateFragment on Title { releaseDate { __typename ...TitleReleaseDate } }  fragment TitleTypeFragment on TitleType { id text categories { id text value } canHaveEpisodes isEpisode isSeries displayableProperty { value { plainText } } }  fragment ImageBase on Image { id url height width createdOn { date } }  fragment TitleBase on Title { __typename id ...TitleTextDataFragment releaseYear { __typename ...YearRangeFragment } ...LocalizedWideReleaseDateFragment titleType { __typename ...TitleTypeFragment } primaryImage { __typename ...ImageBase } }  fragment LocalizedStringFragment on LocalizedString { language value }  fragment TitleCertificate on Certificate { id rating ratingsBody { id text } ratingReason country { id } }  fragment NameBase on Name { id nameText { text } primaryImage { __typename ...ImageBase } }  fragment VideoPlaybackURLFragment on PlaybackURL { url videoDefinition videoMimeType displayName { __typename ...LocalizedStringFragment } metricDimensions { name value } }  fragment ThumbnailBase on Thumbnail { url height width }  fragment VideoBaseFragment on Video { id name { language value } createdDate description { __typename ...LocalizedStringFragment } contentType { id displayName { __typename ...LocalizedStringFragment } } isMature primaryTitle { __typename ...TitleBase certificate { __typename ...TitleCertificate } ratingsSummary { aggregateRating } principalCreditsV2(filter: { mode: "TOP_CAST" } ) { credits(limit: 4) { name { __typename ...NameBase } } } } playbackURLs { __typename ...VideoPlaybackURLFragment } previewURLs { __typename ...VideoPlaybackURLFragment } runtime { value } thumbnail { __typename ...ThumbnailBase } videoDimensions { appearance aspectRatio } }"""
