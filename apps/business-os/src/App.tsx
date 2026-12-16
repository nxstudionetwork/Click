import { lazy, Suspense, useEffect, useState, type ReactNode } from 'react';
import { Navigate, Route, Routes, useLocation } from 'react-router-dom';
import { ErrorState } from '@click/ui';
import { Shell } from './components/Shell';
import { Empty, Forbidden, MfaNeeded, PageLoader } from './components/ui';
import { useAccess } from './session/access';
import { useOSSession } from './session/OSSession';
import { Splash } from './pages/Splash';
import { LoginPage } from './pages/LoginPage';

const lazyPage = <K extends string>(loader: () => Promise<Record<K, React.ComponentType>>, name: K) =>
  lazy(() => loader().then((m) => ({ default: m[name] })));

const InvitePage = lazyPage(() => import('./pages/InvitePage'), 'InvitePage');
const OnboardingPage = lazyPage(() => import('./pages/OnboardingPage'), 'OnboardingPage');
const SessionEndedPage = lazyPage(() => import('./pages/SessionEndedPage'), 'SessionEndedPage');
const HomePage = lazyPage(() => import('./pages/HomePage'), 'HomePage');
const MyWorkPage = lazyPage(() => import('./pages/MyWorkPage'), 'MyWorkPage');
const ApprovalsPage = lazyPage(() => import('./pages/ApprovalsPage'), 'ApprovalsPage');
const ApprovalDetailPage = lazyPage(() => import('./pages/ApprovalDetailPage'), 'ApprovalDetailPage');
const NewApprovalPage = lazyPage(() => import('./pages/NewApprovalPage'), 'NewApprovalPage');
const TasksPage = lazyPage(() => import('./pages/TasksPage'), 'TasksPage');
const NotificationsPage = lazyPage(() => import('./pages/NotificationsPage'), 'NotificationsPage');
const CalendarPage = lazyPage(() => import('./pages/CalendarPage'), 'CalendarPage');
const SearchPage = lazyPage(() => import('./pages/SearchPage'), 'SearchPage');
const ProfilePage = lazyPage(() => import('./pages/ProfilePage'), 'ProfilePage');
const AlertsPage = lazyPage(() => import('./pages/AlertsPage'), 'AlertsPage');
const BuddyLearningPage = lazyPage(() => import('./pages/BuddyLearningPage'), 'BuddyLearningPage');
const AnnouncementsPage = lazyPage(() => import('./pages/AnnouncementsPage'), 'AnnouncementsPage');
const PeopleLayout = lazyPage(() => import('./pages/people/common'), 'PeopleLayout');
const pCore = () => import('./pages/people/core');
const pTalent = () => import('./pages/people/talent');
const pWork = () => import('./pages/people/workforce');
const pGrowth = () => import('./pages/people/growth');
const pCare = () => import('./pages/people/care');
const pAccess = () => import('./pages/access');
const AccessLayout = lazyPage(pAccess, 'AccessLayout');
const AccessHome = lazyPage(pAccess, 'AccessHome');
const MyAccess = lazyPage(pAccess, 'MyAccess');
const EffectiveAccess = lazyPage(pAccess, 'EffectiveAccess');
const AccessSimulator = lazyPage(pAccess, 'Simulator');
const AccessWhoHas = lazyPage(pAccess, 'WhoHas');
const AccessCompare = lazyPage(pAccess, 'Compare');
const AccessPackages = lazyPage(pAccess, 'Packages');
const AccessRequests = lazyPage(pAccess, 'Requests');
const AccessReviews = lazyPage(pAccess, 'Reviews');
const AccessSoD = lazyPage(pAccess, 'SoD');
const AccessEmergency = lazyPage(pAccess, 'Emergency');
const AccessPrivileged = lazyPage(pAccess, 'Privileged');
const AccessHygiene = lazyPage(pAccess, 'Hygiene');
const AccessSecurity = lazyPage(pAccess, 'SecurityEvents');
const pFin = () => import('./pages/finance');
const pFinMoney = () => import('./pages/finance/money');
const FinanceLayout = lazyPage(pFin, 'FinanceLayout');
const FinanceHome = lazyPage(pFin, 'FinanceHome');
const FinPlatform = lazyPage(pFin, 'Platform');
const FinCash = lazyPage(pFin, 'Cash');
const FinJournals = lazyPage(pFin, 'Journals');
const FinAccounts = lazyPage(pFin, 'Accounts');
const FinPeriods = lazyPage(pFin, 'Periods');
const FinReports = lazyPage(pFin, 'Reports');
const FinTax = lazyPage(pFin, 'Tax');
const FinControls = lazyPage(pFin, 'Controls');
const FinSettings = lazyPage(pFin, 'Settings');
const FinReceivables = lazyPage(pFinMoney, 'Receivables');
const FinPayables = lazyPage(pFinMoney, 'Payables');
const FinPayments = lazyPage(pFinMoney, 'Payments');
const FinSettlements = lazyPage(pFinMoney, 'Settlements');
const FinStatements = lazyPage(pFinMoney, 'Statements');
const FinAgreements = lazyPage(pFinMoney, 'Agreements');
const FinDisputes = lazyPage(pFinMoney, 'Disputes');
const FinExpenses = lazyPage(pFinMoney, 'Expenses');
const FinBudgets = lazyPage(pFinMoney, 'Budgets');
const FinAssets = lazyPage(pFinMoney, 'Assets');
const FinReconciliation = lazyPage(pFinMoney, 'Reconciliation');
const pProc = () => import('./pages/procurement');
const pProcMore = () => import('./pages/procurement/more');
const ProcurementLayout = lazyPage(pProc, 'ProcurementLayout');
const ProcurementHome = lazyPage(pProc, 'ProcurementHome');
const ProcRequests = lazyPage(pProc, 'Requests');
const ProcSourcing = lazyPage(pProc, 'Sourcing');
const ProcOrders = lazyPage(pProc, 'Orders');
const ProcReceiving = lazyPage(pProc, 'Receiving');
const ProcSuppliers = lazyPage(pProcMore, 'Suppliers');
const ProcContracts = lazyPage(pProcMore, 'Contracts');
const ProcRecurring = lazyPage(pProcMore, 'Recurring');
const ProcExceptions = lazyPage(pProcMore, 'Exceptions');
const ProcConflicts = lazyPage(pProcMore, 'Conflicts');
const ProcPolicies = lazyPage(pProcMore, 'Policies');
const ProcAnalytics = lazyPage(pProcMore, 'Analytics');
const ProcSettings = lazyPage(pProcMore, 'Settings');
const pInv = () => import('./pages/inventory');
const pInvOps = () => import('./pages/inventory/ops');
const pInvCtl = () => import('./pages/inventory/control');
const InventoryLayout = lazyPage(pInv, 'InventoryLayout');
const InventoryHome = lazyPage(pInv, 'InventoryHome');
const InvItems = lazyPage(pInv, 'Items');
const InvStock = lazyPage(pInv, 'Stock');
const InvLedger = lazyPage(pInv, 'Ledger');
const InvPartnerStock = lazyPage(pInv, 'PartnerStock');
const InvWarehouses = lazyPage(pInv, 'Warehouses');
const InvReceiving = lazyPage(pInvOps, 'Receiving');
const InvFulfillment = lazyPage(pInvOps, 'Fulfillment');
const InvTransfers = lazyPage(pInvOps, 'Transfers');
const InvOperator = lazyPage(pInvOps, 'Operator');
const InvCounts = lazyPage(pInvCtl, 'Counts');
const InvAdjustments = lazyPage(pInvCtl, 'Adjustments');
const InvQuality = lazyPage(pInvCtl, 'Quality');
const InvExpiry = lazyPage(pInvCtl, 'Expiry');
const InvReturns = lazyPage(pInvCtl, 'Returns');
const InvReplenishment = lazyPage(pInvCtl, 'Replenishment');
const InvValuation = lazyPage(pInvCtl, 'Valuation');
const InvAnalytics = lazyPage(pInvCtl, 'Analytics');
const InvExceptions = lazyPage(pInvCtl, 'Exceptions');
const InvSettings = lazyPage(pInvCtl, 'Settings');
const pSc = () => import('./pages/supply-chain');
const pScMore = () => import('./pages/supply-chain/more');
const SupplyChainLayout = lazyPage(pSc, 'SupplyChainLayout');
const SupplyChainHome = lazyPage(pSc, 'SupplyChainHome');
const ScControlTower = lazyPage(pSc, 'ControlTower');
const ScNetwork = lazyPage(pSc, 'Network');
const ScShipments = lazyPage(pSc, 'Shipments');
const ScDelivery = lazyPage(pSc, 'Delivery');
const ScMobileDelivery = lazyPage(pSc, 'MobileDelivery');
const ScInbound = lazyPage(pScMore, 'Inbound');
const ScRoutes = lazyPage(pScMore, 'Routes');
const ScReturns = lazyPage(pScMore, 'Returns');
const ScCarriers = lazyPage(pScMore, 'Carriers');
const ScCost = lazyPage(pScMore, 'Cost');
const ScPlanning = lazyPage(pScMore, 'Planning');
const ScScenarios = lazyPage(pScMore, 'Scenarios');
const ScRisk = lazyPage(pScMore, 'Risk');
const ScExceptions = lazyPage(pScMore, 'Exceptions');
const ScAnalytics = lazyPage(pScMore, 'Analytics');
const ScSettings = lazyPage(pScMore, 'Settings');
const pSales = () => import('./pages/sales');
const pSalesMore = () => import('./pages/sales/more');
const SalesLayout = lazyPage(pSales, 'SalesLayout');
const SalesHome = lazyPage(pSales, 'SalesHome');
const SaLeads = lazyPage(pSales, 'Leads');
const SaOpps = lazyPage(pSales, 'Opportunities');
const SaQuotes = lazyPage(pSales, 'Quotes');
const SaOrders = lazyPage(pSales, 'Orders');
const SaAccounts = lazyPage(pSales, 'Accounts');
const SaPricing = lazyPage(pSalesMore, 'Pricing');
const SaPromotions = lazyPage(pSalesMore, 'Promotions');
const SaSubscriptions = lazyPage(pSalesMore, 'Subscriptions');
const SaMarketplace = lazyPage(pSalesMore, 'Marketplace');
const SaAfterSales = lazyPage(pSalesMore, 'AfterSales');
const SaTargets = lazyPage(pSalesMore, 'Targets');
const SaForecast = lazyPage(pSalesMore, 'Forecast');
const SaAnalytics = lazyPage(pSalesMore, 'Analytics');
const SaRisk = lazyPage(pSalesMore, 'Risk');
const SaSettings = lazyPage(pSalesMore, 'Settings');
const pCrm = () => import('./pages/crm');
const CrmLayout = lazyPage(pCrm, 'CrmLayout');
const CrmHome = lazyPage(pCrm, 'CrmHome');
const CrCustomers = lazyPage(pCrm, 'Customers');
const CrAccounts = lazyPage(pCrm, 'Accounts');
const CrSegments = lazyPage(pCrm, 'Segments');
const CrRetention = lazyPage(pCrm, 'Retention');
const CrFeedback = lazyPage(pCrm, 'Feedback');
const CrSuccess = lazyPage(pCrm, 'Success');
const CrPrivacy = lazyPage(pCrm, 'Privacy');
const CrQuality = lazyPage(pCrm, 'Quality');
const CrAnalytics = lazyPage(pCrm, 'Analytics');
const CrSettings = lazyPage(pCrm, 'Settings');
const CrTasks = lazyPage(pCrm, 'Tasks');
const pLoc = () => import('./pages/locations');
const LocationsLayout = lazyPage(pLoc, 'LocationsLayout');
const LocationsHome = lazyPage(pLoc, 'LocationsHome');
const LoList = lazyPage(pLoc, 'LocationsList');
const LoBranches = lazyPage(pLoc, 'Branches');
const LoNetwork = lazyPage(pLoc, 'Network');
const LoCoverage = lazyPage(pLoc, 'Coverage');
const LoRequests = lazyPage(pLoc, 'Requests');
const LoCompliance = lazyPage(pLoc, 'Compliance');
const LoQuality = lazyPage(pLoc, 'Quality');
const LoAnalytics = lazyPage(pLoc, 'Analytics');
const LoSettings = lazyPage(pLoc, 'Settings');
const pOps = () => import('./pages/operations');
const OpsLayout = lazyPage(pOps, 'OpsLayout');
const OpsHome = lazyPage(pOps, 'OpsHome');
const OpDaily = lazyPage(pOps, 'Daily');
const OpQueue = lazyPage(pOps, 'WorkQueue');
const OpWorkOrders = lazyPage(pOps, 'WorkOrders');
const OpField = lazyPage(pOps, 'Field');
const OpIncidents = lazyPage(pOps, 'Incidents');
const OpExceptions = lazyPage(pOps, 'Exceptions');
const OpInspections = lazyPage(pOps, 'Inspections');
const OpProcesses = lazyPage(pOps, 'Processes');
const OpCapacity = lazyPage(pOps, 'Capacity');
const OpPlans = lazyPage(pOps, 'Plans');
const OpImprove = lazyPage(pOps, 'Improvement');
const OpTower = lazyPage(pOps, 'ControlTower');
const OpAnalytics = lazyPage(pOps, 'Analytics');
const OpSettings = lazyPage(pOps, 'Settings');
const pPrj = () => import('./pages/projects');
const PrjLayout = lazyPage(pPrj, 'PrjLayout');
const PrjHome = lazyPage(pPrj, 'PrjHome');
const PjMyWork = lazyPage(pPrj, 'MyWork');
const PjList = lazyPage(pPrj, 'ProjectList');
const PjWorkspace = lazyPage(pPrj, 'ProjectWorkspace');
const PjTasks = lazyPage(pPrj, 'Tasks');
const PjRaid = lazyPage(pPrj, 'Raid');
const PjChanges = lazyPage(pPrj, 'Changes');
const PjStrategy = lazyPage(pPrj, 'Strategy');
const PjPortfolio = lazyPage(pPrj, 'Portfolio');
const PjCapacity = lazyPage(pPrj, 'Capacity');
const PjTime = lazyPage(pPrj, 'Time');
const PjBenefits = lazyPage(pPrj, 'Benefits');
const PjSettings = lazyPage(pPrj, 'Settings');
const pLeg = () => import('./pages/legal');
const LegalLayout = lazyPage(pLeg, 'LegalLayout');
const LegalHome = lazyPage(pLeg, 'LegalHome');
const LgRequests = lazyPage(pLeg, 'Requests');
const LgContracts = lazyPage(pLeg, 'Contracts');
const LgContract = lazyPage(pLeg, 'ContractWorkspace');
const LgObligations = lazyPage(pLeg, 'Obligations');
const LgRenewals = lazyPage(pLeg, 'Renewals');
const LgMatters = lazyPage(pLeg, 'Matters');
const LgDeadlines = lazyPage(pLeg, 'Deadlines');
const LgHolds = lazyPage(pLeg, 'Holds');
const LgCounsel = lazyPage(pLeg, 'Counsel');
const LgLibrary = lazyPage(pLeg, 'Library');
const LgEntities = lazyPage(pLeg, 'Entities');
const LgIp = lazyPage(pLeg, 'Ip');
const LgAnalytics = lazyPage(pLeg, 'Analytics');
const LgSettings = lazyPage(pLeg, 'Settings');
const pRisk = () => import('./pages/risk');
const RkLayout = lazyPage(pRisk, 'RiskLayout');
const RkHome = lazyPage(pRisk, 'RiskHome');
const RkMyWork = lazyPage(pRisk, 'MyWork');
const RkMyPolicies = lazyPage(pRisk, 'MyPolicies');
const RkRisks = lazyPage(pRisk, 'Risks');
const RkHeatmap = lazyPage(pRisk, 'Heatmap');
const RkTreatments = lazyPage(pRisk, 'Treatments');
const RkAcceptances = lazyPage(pRisk, 'Acceptances');
const RkAppetite = lazyPage(pRisk, 'Appetite');
const RkKris = lazyPage(pRisk, 'Kris');
const RkFrameworks = lazyPage(pRisk, 'Frameworks');
const RkRequirements = lazyPage(pRisk, 'Requirements');
const RkObligations = lazyPage(pRisk, 'Obligations');
const RkPolicies = lazyPage(pRisk, 'Policies');
const RkControls = lazyPage(pRisk, 'Controls');
const RkTests = lazyPage(pRisk, 'Tests');
const RkEvidence = lazyPage(pRisk, 'EvidencePage');
const RkAssessments = lazyPage(pRisk, 'Assessments');
const RkFindings = lazyPage(pRisk, 'Findings');
const RkActions = lazyPage(pRisk, 'Actions');
const RkExceptions = lazyPage(pRisk, 'Exceptions');
const RkCerts = lazyPage(pRisk, 'Certifications');
const RkAssets = lazyPage(pRisk, 'Assets');
const RkData = lazyPage(pRisk, 'DataAssets');
const RkVulns = lazyPage(pRisk, 'Vulnerabilities');
const RkThreats = lazyPage(pRisk, 'Threats');
const RkAlerts = lazyPage(pRisk, 'Alerts');
const RkIncidents = lazyPage(pRisk, 'Incidents');
const RkAccess = lazyPage(pRisk, 'Access');
const RkThird = lazyPage(pRisk, 'ThirdParties');
const RkServices = lazyPage(pRisk, 'Services');
const RkPlans = lazyPage(pRisk, 'Plans');
const RkRecovery = lazyPage(pRisk, 'RecoveryTests');
const RkCrises = lazyPage(pRisk, 'Crises');
const RkCalendar = lazyPage(pRisk, 'Calendar');
const RkCommittees = lazyPage(pRisk, 'Committees');
const RkAwareness = lazyPage(pRisk, 'Awareness');
const RkAnalytics = lazyPage(pRisk, 'Analytics');
const RkSettings = lazyPage(pRisk, 'Settings');
const pAud = () => import('./pages/assurance');
const AuLayout = lazyPage(pAud, 'AssuranceLayout');
const AuHome = lazyPage(pAud, 'AssuranceHome');
const AuQueue = lazyPage(pAud, 'Queue');
const AuMyItems = lazyPage(pAud, 'MyItems');
const AuCalendar = lazyPage(pAud, 'Calendar');
const AuUniverse = lazyPage(pAud, 'Universe');
const AuCoverage = lazyPage(pAud, 'Coverage');
const AuPlans = lazyPage(pAud, 'Plans');
const AuResources = lazyPage(pAud, 'Resources');
const AuEngagements = lazyPage(pAud, 'Engagements');
const AuWorkspace = lazyPage(pAud, 'EngagementWorkspace');
const AuProcedures = lazyPage(pAud, 'Procedures');
const AuRequests = lazyPage(pAud, 'Requests');
const AuEvidence = lazyPage(pAud, 'Evidence');
const AuPapers = lazyPage(pAud, 'Papers');
const AuSamples = lazyPage(pAud, 'Samples');
const AuInterviews = lazyPage(pAud, 'Interviews');
const AuLimitations = lazyPage(pAud, 'Limitations');
const AuDataTests = lazyPage(pAud, 'DataTests');
const AuFindings = lazyPage(pAud, 'Findings');
const AuActions = lazyPage(pAud, 'Actions');
const AuFollowUp = lazyPage(pAud, 'FollowUp');
const AuReports = lazyPage(pAud, 'Reports');
const AuCommittee = lazyPage(pAud, 'Committee');
const AuAuditors = lazyPage(pAud, 'Auditors');
const AuAnalytics = lazyPage(pAud, 'Analytics');
const AuMethodologies = lazyPage(pAud, 'Methodologies');
const AuTemplates = lazyPage(pAud, 'Templates');
const AuSettings = lazyPage(pAud, 'Settings');
const pBi = () => import('./pages/analytics');
const BiLayout = lazyPage(pBi, 'AnalyticsLayout');
const BiHome = lazyPage(pBi, 'AnalyticsHome');
const BiExecutive = lazyPage(pBi, 'Executive');
const BiFinancials = lazyPage(pBi, 'Financials');
const BiMeasures = lazyPage(pBi, 'Measures');
const BiKpis = lazyPage(pBi, 'KPIs');
const BiAlerts = lazyPage(pBi, 'Alerts');
const BiDashboards = lazyPage(pBi, 'Dashboards');
const BiDashboard = lazyPage(pBi, 'DashboardView');
const BiReports = lazyPage(pBi, 'Reports');
const BiReport = lazyPage(pBi, 'ReportView');
const BiSchedules = lazyPage(pBi, 'Schedules');
const BiExplore = lazyPage(pBi, 'Explore');
const BiAnalyses = lazyPage(pBi, 'Analyses');
const BiAsk = lazyPage(pBi, 'Ask');
const BiForecasts = lazyPage(pBi, 'Forecasts');
const BiScenarios = lazyPage(pBi, 'Scenarios');
const BiInsights = lazyPage(pBi, 'Insights');
const BiDecisions = lazyPage(pBi, 'Decisions');
const BiCatalog = lazyPage(pBi, 'Catalog');
const BiQuality = lazyPage(pBi, 'Quality');
const BiIssues = lazyPage(pBi, 'Issues');
const BiFreshness = lazyPage(pBi, 'Freshness');
const BiWorkspaces = lazyPage(pBi, 'Workspaces');
const BiSettings = lazyPage(pBi, 'Settings');
const pAi = () => import('./pages/ai');
const AiLayout = lazyPage(pAi, 'AILayout');
const AiHome = lazyPage(pAi, 'AIHome');
const AiAssistant = lazyPage(pAi, 'Assistant');
const AiAnalyst = lazyPage(pAi, 'Analyst');
const AiAgents = lazyPage(pAi, 'Agents');
const AiRecommendations = lazyPage(pAi, 'Recommendations');
const AiAutomations = lazyPage(pAi, 'Automations');
const AiBuilder = lazyPage(pAi, 'Builder');
const AiTemplates = lazyPage(pAi, 'Templates');
const AiRuns = lazyPage(pAi, 'Runs');
const AiExceptions = lazyPage(pAi, 'Exceptions');
const AiProcess = lazyPage(pAi, 'Process');
const AiGovernance = lazyPage(pAi, 'Governance');
const AiModels = lazyPage(pAi, 'Models');
const AiEvaluations = lazyPage(pAi, 'Evaluations');
const AiIncidents = lazyPage(pAi, 'Incidents');
const AiRequests = lazyPage(pAi, 'Requests');
const AiUsage = lazyPage(pAi, 'Usage');
const AiSettings = lazyPage(pAi, 'Settings');
const pDocs = () => import('./pages/documents');
const DocsLayout = lazyPage(pDocs, 'DocumentsLayout');
const DocsHome = lazyPage(pDocs, 'DocumentsHome');
const DocsLibrary = lazyPage(pDocs, 'Library');
const DocsFiles = lazyPage(pDocs, 'Files');
const DocsRequests = lazyPage(pDocs, 'Requests');
const DocsReviews = lazyPage(pDocs, 'Reviews');
const DocsTemplates = lazyPage(pDocs, 'Templates');
const DocsKnowledge = lazyPage(pDocs, 'Knowledge');
const DocsAsk = lazyPage(pDocs, 'Ask');
const DocsPolicies = lazyPage(pDocs, 'Policies');
const DocsGraph = lazyPage(pDocs, 'Graph');
const DocsGlossary = lazyPage(pDocs, 'Glossary');
const DocsFeedback = lazyPage(pDocs, 'FeedbackPage');
const DocsQuality = lazyPage(pDocs, 'Quality');
const DocsRecords = lazyPage(pDocs, 'Records');
const DocsRetention = lazyPage(pDocs, 'Retention');
const DocsHolds = lazyPage(pDocs, 'Holds');
const DocsDispositions = lazyPage(pDocs, 'Dispositions');
const DocsSearch = lazyPage(pDocs, 'Search');
const DocsTypes = lazyPage(pDocs, 'Types');
const DocsTaxonomy = lazyPage(pDocs, 'Taxonomy');
const DocsShares = lazyPage(pDocs, 'Shares');
const DocsUsage = lazyPage(pDocs, 'Usage');
const DocsSettings = lazyPage(pDocs, 'Settings');
const pComms = () => import('./pages/communications');
const CommsLayout = lazyPage(pComms, 'CommsLayout');
const CommsHome = lazyPage(pComms, 'CommsHome');
const CommsConversations = lazyPage(pComms, 'Conversations');
const CommsConversation = lazyPage(pComms, 'Conversation');
const CommsChannels = lazyPage(pComms, 'Channels');
const CommsAnnouncements = lazyPage(pComms, 'Announcements');
const CommsMeetings = lazyPage(pComms, 'Meetings');
const CommsCorrespondence = lazyPage(pComms, 'Correspondence');
const CommsBroadcasts = lazyPage(pComms, 'Broadcasts');
const CommsTemplates = lazyPage(pComms, 'Templates');
const CommsPreferences = lazyPage(pComms, 'Preferences');
const CommsHealth = lazyPage(pComms, 'Health');
const CommsDeliveries = lazyPage(pComms, 'Deliveries');
const CommsProviders = lazyPage(pComms, 'Providers');
const CommsAdminConversations = lazyPage(pComms, 'ConversationRedirect');
const CommsModeration = lazyPage(pComms, 'Moderation');
const CommsSettings = lazyPage(pComms, 'Settings');
const pAdmin = () => import('./pages/administration');
const AdminLayout = lazyPage(pAdmin, 'AdminLayout');
const AdminHome = lazyPage(pAdmin, 'AdminHome');
const AdminSettings = lazyPage(pAdmin, 'SettingsPage');
const AdminChanges = lazyPage(pAdmin, 'ChangesPage');
const AdminNumbering = lazyPage(pAdmin, 'NumberingPage');
const AdminModules = lazyPage(pAdmin, 'ModulesPage');
const AdminFlags = lazyPage(pAdmin, 'FlagsPage');
const AdminDirectory = lazyPage(pAdmin, 'DirectoryPage');
const AdminCustomFields = lazyPage(pAdmin, 'CustomFieldsPage');
const AdminPicklists = lazyPage(pAdmin, 'PicklistsPage');
const AdminLayouts = lazyPage(pAdmin, 'LayoutsPage');
const AdminHealth = lazyPage(pAdmin, 'HealthPage');
const AdminJobs = lazyPage(pAdmin, 'JobsPage');
const AdminJobRuns = lazyPage(pAdmin, 'JobRunsPage');
const AdminMaintenance = lazyPage(pAdmin, 'MaintenancePage');
const AdminCredentials = lazyPage(pAdmin, 'CredentialsPage');
const AdminDiagnostics = lazyPage(pAdmin, 'DiagnosticsPage');
const AdminConfiguration = lazyPage(pAdmin, 'ConfigurationPage');
const AdminHistory = lazyPage(pAdmin, 'HistoryPage');
const AdminSearch = lazyPage(pAdmin, 'SearchPage');
const pInt = () => import('./pages/integrations');
const IntLayout = lazyPage(pInt, 'IntegrationsLayout');
const IntHome = lazyPage(pInt, 'IntHome');
const IntCatalog = lazyPage(pInt, 'CatalogPage');
const IntList = lazyPage(pInt, 'IntegrationsPage');
const IntGraph = lazyPage(pInt, 'DependencyMapPage');
const IntConnections = lazyPage(pInt, 'ConnectionsPage');
const IntApis = lazyPage(pInt, 'ApisPage');
const IntClients = lazyPage(pInt, 'ApiClientsPage');
const IntEventTypes = lazyPage(pInt, 'EventTypesPage');
const IntStream = lazyPage(pInt, 'EventStreamPage');
const IntSubs = lazyPage(pInt, 'SubscriptionsPage');
const IntWebhooks = lazyPage(pInt, 'WebhooksPage');
const IntDeliveries = lazyPage(pInt, 'DeliveriesPage');
const IntDlq = lazyPage(pInt, 'DeadLettersPage');
const IntInbound = lazyPage(pInt, 'InboundPage');
const IntMappings = lazyPage(pInt, 'MappingsPage');
const IntSyncs = lazyPage(pInt, 'SyncsPage');
const IntConflicts = lazyPage(pInt, 'ConflictsPage');
const IntRecon = lazyPage(pInt, 'ReconciliationPage');
const IntMonitoring = lazyPage(pInt, 'MonitoringPage');
const IntLogs = lazyPage(pInt, 'LogsPage');
const IntConsole = lazyPage(pInt, 'ConsolePage');
const IntSearch = lazyPage(pInt, 'IntSearchPage');
const pMkt = () => import('./pages/marketing');
const MktLayout = lazyPage(pMkt, 'MktLayout');
const MktHome = lazyPage(pMkt, 'MktHome');
const MkCampaigns = lazyPage(pMkt, 'Campaigns');
const MkCalendar = lazyPage(pMkt, 'Calendar');
const MkPrograms = lazyPage(pMkt, 'Programs');
const MkAudiences = lazyPage(pMkt, 'Audiences');
const MkContent = lazyPage(pMkt, 'Content');
const MkJourneys = lazyPage(pMkt, 'Journeys');
const MkAds = lazyPage(pMkt, 'Advertising');
const MkReferrals = lazyPage(pMkt, 'Referrals');
const MkAnalytics = lazyPage(pMkt, 'Analytics');
const MkSettings = lazyPage(pMkt, 'Settings');
const pRel = () => import('./pages/partners');
const pRelMore = () => import('./pages/partners/more');
const pRelAcc = () => import('./pages/partners/accounts');
const RelAccounts = lazyPage(pRelAcc, 'PartnerAccounts');
const RelSupport = lazyPage(pRelAcc, 'PartnerSupport');
const PartnersLayout = lazyPage(pRel, 'PartnersLayout');
const PartnersHome = lazyPage(pRel, 'PartnersHome');
const RelOrganizations = lazyPage(pRel, 'Organizations');
const RelRelationships = lazyPage(pRel, 'Relationships');
const RelPortal = lazyPage(pRel, 'Portal');
const RelOnboarding = lazyPage(pRelMore, 'Onboarding');
const RelCompliance = lazyPage(pRelMore, 'Compliance');
const RelLifecycle = lazyPage(pRelMore, 'Lifecycle');
const RelPerformance = lazyPage(pRelMore, 'Performance');
const RelCases = lazyPage(pRelMore, 'Cases');
const RelTerms = lazyPage(pRelMore, 'Terms');
const RelRiskFlags = lazyPage(pRelMore, 'RiskFlags');
const RelAnalytics = lazyPage(pRelMore, 'Analytics');
const RelSettings = lazyPage(pRelMore, 'Settings');
const HRHome = lazyPage(pCore, 'HRHome');
const Directory = lazyPage(pCore, 'Directory');
const Profile360 = lazyPage(pCore, 'Profile');
const OrgChart = lazyPage(pCore, 'OrgChart');
const MyHR = lazyPage(pCore, 'MyHR');
const Positions = lazyPage(pTalent, 'Positions');
const Recruitment = lazyPage(pTalent, 'Recruitment');
const Candidates = lazyPage(pTalent, 'Candidates');
const Interviews = lazyPage(pTalent, 'Interviews');
const PeopleOnboarding = lazyPage(pTalent, 'Onboarding');
const Attendance = lazyPage(pWork, 'Attendance');
const Leave = lazyPage(pWork, 'Leave');
const Performance = lazyPage(pGrowth, 'Performance');
const Learning = lazyPage(pGrowth, 'Learning');
const Compensation = lazyPage(pGrowth, 'Compensation');
const Engagement = lazyPage(pGrowth, 'Engagement');
const HRRequests = lazyPage(pCare, 'Requests');
const HRCases = lazyPage(pCare, 'Cases');
const Lifecycle = lazyPage(pCare, 'Lifecycle');
const HRAnalytics = lazyPage(pCare, 'Analytics');
const HRSettings = lazyPage(pCare, 'HRSettings');
const ModulePage = lazyPage(() => import('./pages/ModulePage'), 'ModulePage');
const HelpPage = lazyPage(() => import('./pages/HelpPage'), 'HelpPage');
const SettingsLayout = lazyPage(() => import('./pages/settings/SettingsLayout'), 'SettingsLayout');
const PreferencesPage = lazyPage(() => import('./pages/settings/PreferencesPage'), 'PreferencesPage');
const SecurityPage = lazyPage(() => import('./pages/settings/SecurityPage'), 'SecurityPage');
const OrganizationPage = lazyPage(() => import('./pages/settings/OrganizationPage'), 'OrganizationPage');
const UsersPage = lazyPage(() => import('./pages/settings/UsersPage'), 'UsersPage');
const UserDetailPage = lazyPage(() => import('./pages/settings/UserDetailPage'), 'UserDetailPage');
const RolesPage = lazyPage(() => import('./pages/settings/RolesPage'), 'RolesPage');
const RoleDetailPage = lazyPage(() => import('./pages/settings/RoleDetailPage'), 'RoleDetailPage');
const WorkflowsPage = lazyPage(() => import('./pages/settings/WorkflowsPage'), 'WorkflowsPage');
const AuditPage = lazyPage(() => import('./pages/settings/AuditPage'), 'AuditPage');
const SystemPage = lazyPage(() => import('./pages/settings/SystemPage'), 'SystemPage');
const IntegrationsPage = lazyPage(() => import('./pages/settings/IntegrationsPage'), 'IntegrationsPage');

const SPLASH_MIN_MS = 1200;

function useTheme() {
  const { context } = useOSSession();
  const theme = context?.account.preferences.appearance?.theme ?? 'system';
  useEffect(() => {
    const apply = () => {
      const dark = theme === 'dark' || (theme === 'system' && window.matchMedia('(prefers-color-scheme: dark)').matches);
      document.documentElement.dataset.theme = dark ? 'dark' : 'light';
    };
    apply();
    const mq = window.matchMedia('(prefers-color-scheme: dark)');
    mq.addEventListener('change', apply);
    return () => mq.removeEventListener('change', apply);
  }, [theme]);
}

/** UX routing only. The API authenticates and authorizes every request on its own. */
function SignedIn({ children }: { children: ReactNode }) {
  const { status, context, contextError, refetchContext } = useOSSession();
  const location = useLocation();
  if (status === 'expired') return <Navigate to="/session-ended" replace />;
  if (status !== 'signed_in') return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />;
  if (!context) {
    return contextError
      ? <main className="center-page"><ErrorState error={contextError} onRetry={refetchContext} /></main>
      : <PageLoader label="Loading your workspace" />;
  }
  if (context.account.onboardingRequired && location.pathname !== '/onboarding') return <Navigate to="/onboarding" replace />;
  return <>{children}</>;
}

function InShell({ children }: { children: ReactNode }) {
  return (
    <SignedIn>
      <Shell><Suspense fallback={<PageLoader />}>{children}</Suspense></Shell>
    </SignedIn>
  );
}

/** Hides a page unless the person holds at least one of the permissions (the API refuses regardless). */
export function RequirePerm({ any, children }: { any: string[]; children: ReactNode }) {
  const access = useAccess();
  if (any.some(access.can)) return <>{children}</>;
  if (any.some(access.mfaBlocked)) return <MfaNeeded />;
  return <Forbidden />;
}

export function App() {
  const { status, bootError, retryBoot } = useOSSession();
  const [minElapsed, setMinElapsed] = useState(false);
  useTheme();
  useEffect(() => { const t = setTimeout(() => setMinElapsed(true), SPLASH_MIN_MS); return () => clearTimeout(t); }, []);

  if (status === 'booting' || !minElapsed) return <Splash status={status === 'booting' ? 'Securing your session' : 'Loading Business OS'} />;
  if (bootError && status === 'signed_out') {
    return <main className="center-page"><ErrorState error={new Error(bootError)} onRetry={retryBoot} /></main>;
  }

  return (
    <Suspense fallback={<PageLoader />}>
      <Routes>
        <Route path="/" element={<Navigate to={status === 'signed_in' ? '/home' : '/login'} replace />} />
        <Route path="/login" element={status === 'signed_in' ? <Navigate to="/home" replace /> : <LoginPage />} />
        <Route path="/invite/:token" element={<InvitePage />} />
        <Route path="/session-ended" element={<SessionEndedPage />} />
        <Route path="/onboarding" element={<SignedIn><OnboardingPage /></SignedIn>} />

        <Route path="/home" element={<InShell><HomePage /></InShell>} />
        <Route path="/my-work" element={<InShell><MyWorkPage /></InShell>} />
        <Route path="/approvals" element={<InShell><ApprovalsPage /></InShell>} />
        <Route path="/approvals/new" element={<InShell><NewApprovalPage /></InShell>} />
        <Route path="/approvals/:id" element={<InShell><ApprovalDetailPage /></InShell>} />
        <Route path="/tasks" element={<InShell><TasksPage /></InShell>} />
        <Route path="/notifications" element={<InShell><NotificationsPage /></InShell>} />
        <Route path="/calendar" element={<InShell><CalendarPage /></InShell>} />
        <Route path="/search" element={<InShell><SearchPage /></InShell>} />
        <Route path="/profile" element={<InShell><ProfilePage /></InShell>} />
        <Route path="/alerts" element={<InShell><AlertsPage /></InShell>} />
        <Route path="/buddy" element={<InShell><RequirePerm any={['cx.buddy.view']}><BuddyLearningPage /></RequirePerm></InShell>} />
        <Route path="/announcements" element={<InShell><AnnouncementsPage /></InShell>} />
        <Route path="/finance" element={<InShell><FinanceLayout /></InShell>}>
          <Route index element={<FinanceHome />} />
          <Route path="expenses" element={<FinExpenses />} />
          <Route path="platform" element={<RequirePerm any={['finance.overview.view']}><FinPlatform /></RequirePerm>} />
          <Route path="cash" element={<RequirePerm any={['finance.bank.view', 'finance.reconciliation.view']}><FinCash /></RequirePerm>} />
          <Route path="journals" element={<RequirePerm any={['finance.ledger.view']}><FinJournals /></RequirePerm>} />
          <Route path="accounts" element={<RequirePerm any={['finance.ledger.view']}><FinAccounts /></RequirePerm>} />
          <Route path="periods" element={<RequirePerm any={['finance.period.view']}><FinPeriods /></RequirePerm>} />
          <Route path="receivables" element={<RequirePerm any={['finance.invoice.view']}><FinReceivables /></RequirePerm>} />
          <Route path="payables" element={<RequirePerm any={['finance.bill.view']}><FinPayables /></RequirePerm>} />
          <Route path="payments" element={<RequirePerm any={['finance.payment.view']}><FinPayments /></RequirePerm>} />
          <Route path="settlements" element={<RequirePerm any={['finance.settlement.view']}><FinSettlements /></RequirePerm>} />
          <Route path="statements" element={<RequirePerm any={['finance.settlement.view']}><FinStatements /></RequirePerm>} />
          <Route path="agreements" element={<RequirePerm any={['finance.commission.view']}><FinAgreements /></RequirePerm>} />
          <Route path="disputes" element={<RequirePerm any={['finance.dispute.view']}><FinDisputes /></RequirePerm>} />
          <Route path="budgets" element={<RequirePerm any={['finance.budget.view']}><FinBudgets /></RequirePerm>} />
          <Route path="assets" element={<RequirePerm any={['finance.asset.view']}><FinAssets /></RequirePerm>} />
          <Route path="reconciliation" element={<RequirePerm any={['finance.reconciliation.view']}><FinReconciliation /></RequirePerm>} />
          <Route path="tax" element={<RequirePerm any={['finance.tax.view']}><FinTax /></RequirePerm>} />
          <Route path="reports" element={<RequirePerm any={['finance.report.view']}><FinReports /></RequirePerm>} />
          <Route path="controls" element={<RequirePerm any={['finance.report.view']}><FinControls /></RequirePerm>} />
          <Route path="settings" element={<RequirePerm any={['finance.settings.view']}><FinSettings /></RequirePerm>} />
        </Route>
        <Route path="/sales" element={<InShell><SalesLayout /></InShell>}>
          <Route index element={<RequirePerm any={['sales.lead.view', 'sales.opportunity.view', 'sales.quote.view', 'sales.order.view', 'sales.marketplace.view']}><SalesHome /></RequirePerm>} />
          <Route path="leads" element={<RequirePerm any={['sales.lead.view']}><SaLeads /></RequirePerm>} />
          <Route path="opportunities" element={<RequirePerm any={['sales.opportunity.view']}><SaOpps /></RequirePerm>} />
          <Route path="quotes" element={<RequirePerm any={['sales.quote.view']}><SaQuotes /></RequirePerm>} />
          <Route path="orders" element={<RequirePerm any={['sales.order.view']}><SaOrders /></RequirePerm>} />
          <Route path="accounts" element={<RequirePerm any={['sales.account.view']}><SaAccounts /></RequirePerm>} />
          <Route path="pricing" element={<RequirePerm any={['sales.pricing.view']}><SaPricing /></RequirePerm>} />
          <Route path="promotions" element={<RequirePerm any={['sales.promotion.view']}><SaPromotions /></RequirePerm>} />
          <Route path="subscriptions" element={<RequirePerm any={['sales.subscription.view']}><SaSubscriptions /></RequirePerm>} />
          <Route path="marketplace" element={<RequirePerm any={['sales.marketplace.view']}><SaMarketplace /></RequirePerm>} />
          <Route path="after-sales" element={<RequirePerm any={['sales.aftersales.view']}><SaAfterSales /></RequirePerm>} />
          <Route path="targets" element={<RequirePerm any={['sales.target.view']}><SaTargets /></RequirePerm>} />
          <Route path="forecast" element={<RequirePerm any={['sales.forecast.view']}><SaForecast /></RequirePerm>} />
          <Route path="analytics" element={<RequirePerm any={['sales.analytics.view']}><SaAnalytics /></RequirePerm>} />
          <Route path="risk" element={<RequirePerm any={['sales.risk.view']}><SaRisk /></RequirePerm>} />
          <Route path="settings" element={<RequirePerm any={['sales.settings.view']}><SaSettings /></RequirePerm>} />
        </Route>
        <Route path="/crm" element={<InShell><CrmLayout /></InShell>}>
          <Route index element={<RequirePerm any={['crm.customer.view']}><CrmHome /></RequirePerm>} />
          <Route path="customers" element={<RequirePerm any={['crm.customer.view']}><CrCustomers /></RequirePerm>} />
          <Route path="accounts" element={<RequirePerm any={['crm.account.view']}><CrAccounts /></RequirePerm>} />
          <Route path="segments" element={<RequirePerm any={['crm.segment.view']}><CrSegments /></RequirePerm>} />
          <Route path="retention" element={<RequirePerm any={['crm.retention.view']}><CrRetention /></RequirePerm>} />
          <Route path="feedback" element={<RequirePerm any={['crm.feedback.view']}><CrFeedback /></RequirePerm>} />
          <Route path="success" element={<RequirePerm any={['crm.success.view']}><CrSuccess /></RequirePerm>} />
          <Route path="privacy" element={<RequirePerm any={['crm.consent.view']}><CrPrivacy /></RequirePerm>} />
          <Route path="quality" element={<RequirePerm any={['crm.quality.view']}><CrQuality /></RequirePerm>} />
          <Route path="analytics" element={<RequirePerm any={['crm.analytics.view']}><CrAnalytics /></RequirePerm>} />
          <Route path="settings" element={<RequirePerm any={['crm.settings.view']}><CrSettings /></RequirePerm>} />
          <Route path="tasks" element={<RequirePerm any={['crm.activity.view']}><CrTasks /></RequirePerm>} />
        </Route>
        <Route path="/locations" element={<InShell><LocationsLayout /></InShell>}>
          <Route index element={<RequirePerm any={['locations.location.view']}><LocationsHome /></RequirePerm>} />
          <Route path="list" element={<RequirePerm any={['locations.location.view']}><LoList /></RequirePerm>} />
          <Route path="branches" element={<RequirePerm any={['locations.branch.view']}><LoBranches /></RequirePerm>} />
          <Route path="network" element={<RequirePerm any={['locations.location.view']}><LoNetwork /></RequirePerm>} />
          <Route path="coverage" element={<RequirePerm any={['locations.coverage.view']}><LoCoverage /></RequirePerm>} />
          <Route path="requests" element={<RequirePerm any={['locations.location.view']}><LoRequests /></RequirePerm>} />
          <Route path="compliance" element={<RequirePerm any={['locations.compliance.view']}><LoCompliance /></RequirePerm>} />
          <Route path="quality" element={<RequirePerm any={['locations.location.edit']}><LoQuality /></RequirePerm>} />
          <Route path="analytics" element={<RequirePerm any={['locations.analytics.view']}><LoAnalytics /></RequirePerm>} />
          <Route path="settings" element={<RequirePerm any={['locations.settings.view']}><LoSettings /></RequirePerm>} />
        </Route>
        <Route path="/operations" element={<InShell><OpsLayout /></InShell>}>
          <Route index element={<RequirePerm any={['operations.overview.view', 'operations.task.view']}><OpsHome /></RequirePerm>} />
          <Route path="daily" element={<RequirePerm any={['operations.overview.view']}><OpDaily /></RequirePerm>} />
          <Route path="queue" element={<RequirePerm any={['operations.task.view']}><OpQueue /></RequirePerm>} />
          <Route path="work-orders" element={<RequirePerm any={['operations.task.view']}><OpWorkOrders /></RequirePerm>} />
          <Route path="field" element={<RequirePerm any={['operations.field.view']}><OpField /></RequirePerm>} />
          <Route path="incidents" element={<RequirePerm any={['operations.incident.view']}><OpIncidents /></RequirePerm>} />
          <Route path="exceptions" element={<RequirePerm any={['operations.exception.view']}><OpExceptions /></RequirePerm>} />
          <Route path="inspections" element={<RequirePerm any={['operations.quality.view']}><OpInspections /></RequirePerm>} />
          <Route path="processes" element={<RequirePerm any={['operations.process.view']}><OpProcesses /></RequirePerm>} />
          <Route path="capacity" element={<RequirePerm any={['operations.capacity.view']}><OpCapacity /></RequirePerm>} />
          <Route path="plans" element={<RequirePerm any={['operations.plan.view']}><OpPlans /></RequirePerm>} />
          <Route path="improvement" element={<RequirePerm any={['operations.improvement.view']}><OpImprove /></RequirePerm>} />
          <Route path="control-tower" element={<RequirePerm any={['operations.overview.view']}><OpTower /></RequirePerm>} />
          <Route path="analytics" element={<RequirePerm any={['operations.analytics.view']}><OpAnalytics /></RequirePerm>} />
          <Route path="settings" element={<RequirePerm any={['operations.settings.view']}><OpSettings /></RequirePerm>} />
        </Route>
        <Route path="/projects" element={<InShell><PrjLayout /></InShell>}>
          <Route index element={<RequirePerm any={['projects.project.view', 'projects.task.view', 'projects.timesheet.submit', 'projects.portfolio.view']}><PrjHome /></RequirePerm>} />
          <Route path="my-work" element={<RequirePerm any={['projects.project.view', 'projects.task.view', 'projects.timesheet.submit', 'projects.portfolio.view']}><PjMyWork /></RequirePerm>} />
          <Route path="list" element={<RequirePerm any={['projects.project.view', 'projects.task.view']}><PjList /></RequirePerm>} />
          <Route path="p/:id" element={<RequirePerm any={['projects.project.view', 'projects.task.view', 'projects.timesheet.submit', 'projects.portfolio.view']}><PjWorkspace /></RequirePerm>} />
          <Route path="tasks" element={<RequirePerm any={['projects.task.view']}><PjTasks /></RequirePerm>} />
          <Route path="raid" element={<RequirePerm any={['projects.raid.view']}><PjRaid /></RequirePerm>} />
          <Route path="changes" element={<RequirePerm any={['projects.change.view']}><PjChanges /></RequirePerm>} />
          <Route path="strategy" element={<RequirePerm any={['projects.portfolio.view']}><PjStrategy /></RequirePerm>} />
          <Route path="portfolio" element={<RequirePerm any={['projects.portfolio.view', 'projects.analytics.view']}><PjPortfolio /></RequirePerm>} />
          <Route path="capacity" element={<RequirePerm any={['projects.resource.view']}><PjCapacity /></RequirePerm>} />
          <Route path="time" element={<RequirePerm any={['projects.timesheet.submit', 'projects.timesheet.approve']}><PjTime /></RequirePerm>} />
          <Route path="benefits" element={<RequirePerm any={['projects.project.view']}><PjBenefits /></RequirePerm>} />
          <Route path="settings" element={<RequirePerm any={['projects.settings.view']}><PjSettings /></RequirePerm>} />
        </Route>
        <Route path="/legal" element={<InShell><LegalLayout /></InShell>}>
          <Route index element={<RequirePerm any={['legal.request.create', 'legal.contract.view', 'legal.matter.view', 'legal.obligation.view']}><LegalHome /></RequirePerm>} />
          <Route path="requests" element={<RequirePerm any={['legal.request.create', 'legal.request.manage']}><LgRequests /></RequirePerm>} />
          <Route path="contracts" element={<RequirePerm any={['legal.contract.view']}><LgContracts /></RequirePerm>} />
          <Route path="contracts/:id" element={<RequirePerm any={['legal.contract.view', 'legal.request.create']}><LgContract /></RequirePerm>} />
          <Route path="obligations" element={<RequirePerm any={['legal.obligation.view']}><LgObligations /></RequirePerm>} />
          <Route path="renewals" element={<RequirePerm any={['legal.contract.view']}><LgRenewals /></RequirePerm>} />
          <Route path="matters" element={<RequirePerm any={['legal.matter.view']}><LgMatters /></RequirePerm>} />
          <Route path="deadlines" element={<RequirePerm any={['legal.matter.view']}><LgDeadlines /></RequirePerm>} />
          <Route path="holds" element={<RequirePerm any={['legal.hold.view']}><LgHolds /></RequirePerm>} />
          <Route path="counsel" element={<RequirePerm any={['legal.counsel.view']}><LgCounsel /></RequirePerm>} />
          <Route path="library" element={<RequirePerm any={['legal.template.view']}><LgLibrary /></RequirePerm>} />
          <Route path="entities" element={<RequirePerm any={['legal.entity.view']}><LgEntities /></RequirePerm>} />
          <Route path="ip" element={<RequirePerm any={['legal.ip.view']}><LgIp /></RequirePerm>} />
          <Route path="analytics" element={<RequirePerm any={['legal.analytics.view']}><LgAnalytics /></RequirePerm>} />
          <Route path="settings" element={<RequirePerm any={['legal.settings.view']}><LgSettings /></RequirePerm>} />
        </Route>
        <Route path="/risk" element={<InShell><RkLayout /></InShell>}>
          <Route index element={<RequirePerm any={['risk.risk.view', 'risk.compliance.view', 'risk.policy.view', 'risk.control.view', 'risk.security.view', 'risk.incident.view', 'risk.incident.create', 'risk.third_party.view', 'risk.continuity.view', 'risk.governance.view']}><RkHome /></RequirePerm>} />
          <Route path="my-work" element={<RkMyWork />} />
          <Route path="my-policies" element={<RkMyPolicies />} />
          <Route path="risks" element={<RequirePerm any={['risk.risk.view']}><RkRisks /></RequirePerm>} />
          <Route path="heatmap" element={<RequirePerm any={['risk.risk.view']}><RkHeatmap /></RequirePerm>} />
          <Route path="treatments" element={<RequirePerm any={['risk.risk.view']}><RkTreatments /></RequirePerm>} />
          <Route path="acceptances" element={<RequirePerm any={['risk.acceptance.view']}><RkAcceptances /></RequirePerm>} />
          <Route path="appetite" element={<RequirePerm any={['risk.appetite.view']}><RkAppetite /></RequirePerm>} />
          <Route path="kris" element={<RequirePerm any={['risk.kri.view']}><RkKris /></RequirePerm>} />
          <Route path="frameworks" element={<RequirePerm any={['risk.compliance.view']}><RkFrameworks /></RequirePerm>} />
          <Route path="requirements" element={<RequirePerm any={['risk.compliance.view']}><RkRequirements /></RequirePerm>} />
          <Route path="obligations" element={<RequirePerm any={['risk.compliance.view']}><RkObligations /></RequirePerm>} />
          <Route path="policies" element={<RequirePerm any={['risk.policy.view']}><RkPolicies /></RequirePerm>} />
          <Route path="controls" element={<RequirePerm any={['risk.control.view']}><RkControls /></RequirePerm>} />
          <Route path="tests" element={<RequirePerm any={['risk.control_test.view']}><RkTests /></RequirePerm>} />
          <Route path="evidence" element={<RequirePerm any={['risk.evidence.view']}><RkEvidence /></RequirePerm>} />
          <Route path="assessments" element={<RequirePerm any={['risk.assessment.view']}><RkAssessments /></RequirePerm>} />
          <Route path="findings" element={<RequirePerm any={['risk.finding.view']}><RkFindings /></RequirePerm>} />
          <Route path="actions" element={<RequirePerm any={['risk.action.view']}><RkActions /></RequirePerm>} />
          <Route path="exceptions" element={<RequirePerm any={['risk.exception.view']}><RkExceptions /></RequirePerm>} />
          <Route path="certifications" element={<RequirePerm any={['risk.compliance.view']}><RkCerts /></RequirePerm>} />
          <Route path="assets" element={<RequirePerm any={['risk.security.view']}><RkAssets /></RequirePerm>} />
          <Route path="data" element={<RequirePerm any={['risk.security.view']}><RkData /></RequirePerm>} />
          <Route path="vulnerabilities" element={<RequirePerm any={['risk.vulnerability.view']}><RkVulns /></RequirePerm>} />
          <Route path="threats" element={<RequirePerm any={['risk.security.view']}><RkThreats /></RequirePerm>} />
          <Route path="alerts" element={<RequirePerm any={['risk.alert.view']}><RkAlerts /></RequirePerm>} />
          <Route path="incidents" element={<RequirePerm any={['risk.incident.view']}><RkIncidents /></RequirePerm>} />
          <Route path="access" element={<RequirePerm any={['risk.security.view']}><RkAccess /></RequirePerm>} />
          <Route path="third-parties" element={<RequirePerm any={['risk.third_party.view']}><RkThird /></RequirePerm>} />
          <Route path="services" element={<RequirePerm any={['risk.continuity.view']}><RkServices /></RequirePerm>} />
          <Route path="plans" element={<RequirePerm any={['risk.continuity.view']}><RkPlans /></RequirePerm>} />
          <Route path="recovery-tests" element={<RequirePerm any={['risk.continuity.view']}><RkRecovery /></RequirePerm>} />
          <Route path="crises" element={<RequirePerm any={['risk.crisis.view']}><RkCrises /></RequirePerm>} />
          <Route path="calendar" element={<RequirePerm any={['risk.governance.view', 'risk.compliance.view']}><RkCalendar /></RequirePerm>} />
          <Route path="committees" element={<RequirePerm any={['risk.governance.view']}><RkCommittees /></RequirePerm>} />
          <Route path="awareness" element={<RequirePerm any={['risk.governance.view']}><RkAwareness /></RequirePerm>} />
          <Route path="analytics" element={<RequirePerm any={['risk.analytics.view']}><RkAnalytics /></RequirePerm>} />
          <Route path="settings" element={<RequirePerm any={['risk.settings.view']}><RkSettings /></RequirePerm>} />
        </Route>
        <Route path="/assurance" element={<InShell><AuLayout /></InShell>}>
          <Route index element={<AuHome />} />
          <Route path="my-work" element={<AuMyItems />} />
          <Route path="queue" element={<RequirePerm any={['assurance.engagement.view']}><AuQueue /></RequirePerm>} />
          <Route path="calendar" element={<RequirePerm any={['assurance.engagement.view']}><AuCalendar /></RequirePerm>} />
          <Route path="universe" element={<RequirePerm any={['assurance.universe.view']}><AuUniverse /></RequirePerm>} />
          <Route path="coverage" element={<RequirePerm any={['assurance.universe.view']}><AuCoverage /></RequirePerm>} />
          <Route path="plans" element={<RequirePerm any={['assurance.plan.view']}><AuPlans /></RequirePerm>} />
          <Route path="resources" element={<RequirePerm any={['assurance.auditor.view']}><AuResources /></RequirePerm>} />
          <Route path="engagements" element={<RequirePerm any={['assurance.engagement.view']}><AuEngagements /></RequirePerm>} />
          <Route path="engagements/:id" element={<RequirePerm any={['assurance.engagement.view']}><AuWorkspace /></RequirePerm>} />
          <Route path="procedures" element={<RequirePerm any={['assurance.fieldwork.view']}><AuProcedures /></RequirePerm>} />
          <Route path="requests" element={<RequirePerm any={['assurance.fieldwork.view']}><AuRequests /></RequirePerm>} />
          <Route path="evidence" element={<RequirePerm any={['assurance.evidence.view']}><AuEvidence /></RequirePerm>} />
          <Route path="papers" element={<RequirePerm any={['assurance.workpaper.view']}><AuPapers /></RequirePerm>} />
          <Route path="samples" element={<RequirePerm any={['assurance.fieldwork.view']}><AuSamples /></RequirePerm>} />
          <Route path="interviews" element={<RequirePerm any={['assurance.fieldwork.view']}><AuInterviews /></RequirePerm>} />
          <Route path="limitations" element={<RequirePerm any={['assurance.fieldwork.view']}><AuLimitations /></RequirePerm>} />
          <Route path="data-tests" element={<RequirePerm any={['assurance.fieldwork.manage']}><AuDataTests /></RequirePerm>} />
          <Route path="findings" element={<RequirePerm any={['assurance.finding.view']}><AuFindings /></RequirePerm>} />
          <Route path="actions" element={<RequirePerm any={['assurance.action.view']}><AuActions /></RequirePerm>} />
          <Route path="follow-up" element={<RequirePerm any={['assurance.action.view']}><AuFollowUp /></RequirePerm>} />
          <Route path="reports" element={<RequirePerm any={['assurance.report.view']}><AuReports /></RequirePerm>} />
          <Route path="committee" element={<RequirePerm any={['assurance.committee.view']}><AuCommittee /></RequirePerm>} />
          <Route path="auditors" element={<RequirePerm any={['assurance.auditor.view']}><AuAuditors /></RequirePerm>} />
          <Route path="analytics" element={<RequirePerm any={['assurance.analytics.view']}><AuAnalytics /></RequirePerm>} />
          <Route path="methodologies" element={<RequirePerm any={['assurance.settings.view']}><AuMethodologies /></RequirePerm>} />
          <Route path="templates" element={<RequirePerm any={['assurance.settings.view']}><AuTemplates /></RequirePerm>} />
          <Route path="settings" element={<RequirePerm any={['assurance.settings.view']}><AuSettings /></RequirePerm>} />
        </Route>
        <Route path="/analytics" element={<InShell><BiLayout /></InShell>}>
          <Route index element={<BiHome />} />
          <Route path="executive" element={<RequirePerm any={['analytics.business.view']}><BiExecutive /></RequirePerm>} />
          <Route path="financials" element={<RequirePerm any={['finance.overview.view']}><BiFinancials /></RequirePerm>} />
          <Route path="measures" element={<RequirePerm any={['analytics.kpi.view']}><BiMeasures /></RequirePerm>} />
          <Route path="kpis" element={<RequirePerm any={['analytics.kpi.view']}><BiKpis /></RequirePerm>} />
          <Route path="alerts" element={<RequirePerm any={['analytics.kpi.view']}><BiAlerts /></RequirePerm>} />
          <Route path="dashboards" element={<RequirePerm any={['analytics.dashboard.view']}><BiDashboards /></RequirePerm>} />
          <Route path="dashboards/:id" element={<RequirePerm any={['analytics.dashboard.view']}><BiDashboard /></RequirePerm>} />
          <Route path="reports" element={<RequirePerm any={['analytics.report.view']}><BiReports /></RequirePerm>} />
          <Route path="reports/:id" element={<RequirePerm any={['analytics.report.view']}><BiReport /></RequirePerm>} />
          <Route path="schedules" element={<RequirePerm any={['analytics.report.view']}><BiSchedules /></RequirePerm>} />
          <Route path="explore" element={<RequirePerm any={['analytics.explore.view']}><BiExplore /></RequirePerm>} />
          <Route path="analyses" element={<RequirePerm any={['analytics.explore.view']}><BiAnalyses /></RequirePerm>} />
          <Route path="ask" element={<RequirePerm any={['analytics.explore.view']}><BiAsk /></RequirePerm>} />
          <Route path="forecasts" element={<RequirePerm any={['analytics.forecast.view']}><BiForecasts /></RequirePerm>} />
          <Route path="scenarios" element={<RequirePerm any={['analytics.forecast.view']}><BiScenarios /></RequirePerm>} />
          <Route path="insights" element={<RequirePerm any={['analytics.insight.view']}><BiInsights /></RequirePerm>} />
          <Route path="decisions" element={<RequirePerm any={['analytics.insight.view']}><BiDecisions /></RequirePerm>} />
          <Route path="catalog" element={<RequirePerm any={['analytics.catalog.view']}><BiCatalog /></RequirePerm>} />
          <Route path="quality" element={<RequirePerm any={['analytics.quality.view']}><BiQuality /></RequirePerm>} />
          <Route path="issues" element={<RequirePerm any={['analytics.quality.view']}><BiIssues /></RequirePerm>} />
          <Route path="freshness" element={<RequirePerm any={['analytics.catalog.view']}><BiFreshness /></RequirePerm>} />
          <Route path="workspaces" element={<RequirePerm any={['analytics.workspace.view']}><BiWorkspaces /></RequirePerm>} />
          <Route path="settings" element={<RequirePerm any={['analytics.settings.view']}><BiSettings /></RequirePerm>} />
        </Route>
        <Route path="/ai" element={<InShell><AiLayout /></InShell>}>
          <Route index element={<AiHome />} />
          <Route path="assistant" element={<RequirePerm any={['ai.assistant.view']}><AiAssistant /></RequirePerm>} />
          <Route path="analyst" element={<RequirePerm any={['ai.assistant.view']}><AiAnalyst /></RequirePerm>} />
          <Route path="agents" element={<RequirePerm any={['ai.agent.view']}><AiAgents /></RequirePerm>} />
          <Route path="recommendations" element={<RequirePerm any={['ai.recommendation.view']}><AiRecommendations /></RequirePerm>} />
          <Route path="automations" element={<RequirePerm any={['ai.automation.view']}><AiAutomations /></RequirePerm>} />
          <Route path="builder" element={<RequirePerm any={['ai.automation.create']}><AiBuilder /></RequirePerm>} />
          <Route path="templates" element={<RequirePerm any={['ai.automation.view']}><AiTemplates /></RequirePerm>} />
          <Route path="runs" element={<RequirePerm any={['ai.run.view']}><AiRuns /></RequirePerm>} />
          <Route path="exceptions" element={<RequirePerm any={['ai.run.view']}><AiExceptions /></RequirePerm>} />
          <Route path="process" element={<RequirePerm any={['ai.automation.view']}><AiProcess /></RequirePerm>} />
          <Route path="governance" element={<RequirePerm any={['ai.governance.view', 'ai.emergency.view']}><AiGovernance /></RequirePerm>} />
          <Route path="models" element={<RequirePerm any={['ai.model.view']}><AiModels /></RequirePerm>} />
          <Route path="evaluations" element={<RequirePerm any={['ai.governance.view']}><AiEvaluations /></RequirePerm>} />
          <Route path="incidents" element={<RequirePerm any={['ai.assistant.view']}><AiIncidents /></RequirePerm>} />
          <Route path="requests" element={<RequirePerm any={['ai.assistant.view']}><AiRequests /></RequirePerm>} />
          <Route path="usage" element={<RequirePerm any={['ai.usage.view']}><AiUsage /></RequirePerm>} />
          <Route path="settings" element={<RequirePerm any={['ai.settings.view']}><AiSettings /></RequirePerm>} />
        </Route>
        <Route path="/documents" element={<InShell><DocsLayout /></InShell>}>
          <Route index element={<RequirePerm any={['documents.document.view']}><DocsHome /></RequirePerm>} />
          <Route path="library" element={<RequirePerm any={['documents.document.view']}><DocsLibrary /></RequirePerm>} />
          <Route path="files" element={<RequirePerm any={['documents.document.view']}><DocsFiles /></RequirePerm>} />
          <Route path="requests" element={<RequirePerm any={['documents.document.view']}><DocsRequests /></RequirePerm>} />
          <Route path="reviews" element={<RequirePerm any={['documents.document.view']}><DocsReviews /></RequirePerm>} />
          <Route path="templates" element={<RequirePerm any={['documents.template.view']}><DocsTemplates /></RequirePerm>} />
          <Route path="knowledge" element={<RequirePerm any={['documents.document.view']}><DocsKnowledge /></RequirePerm>} />
          <Route path="ask" element={<RequirePerm any={['documents.document.view']}><DocsAsk /></RequirePerm>} />
          <Route path="policies" element={<RequirePerm any={['documents.document.view']}><DocsPolicies /></RequirePerm>} />
          <Route path="graph" element={<RequirePerm any={['documents.document.view']}><DocsGraph /></RequirePerm>} />
          <Route path="glossary" element={<RequirePerm any={['documents.document.view']}><DocsGlossary /></RequirePerm>} />
          <Route path="feedback" element={<RequirePerm any={['documents.document.view']}><DocsFeedback /></RequirePerm>} />
          <Route path="quality" element={<RequirePerm any={['documents.knowledge.approve']}><DocsQuality /></RequirePerm>} />
          <Route path="records" element={<RequirePerm any={['documents.record.view']}><DocsRecords /></RequirePerm>} />
          <Route path="records/retention" element={<RequirePerm any={['documents.record.view']}><DocsRetention /></RequirePerm>} />
          <Route path="records/holds" element={<RequirePerm any={['documents.record.view']}><DocsHolds /></RequirePerm>} />
          <Route path="records/dispositions" element={<RequirePerm any={['documents.record.view']}><DocsDispositions /></RequirePerm>} />
          <Route path="search" element={<RequirePerm any={['documents.document.view']}><DocsSearch /></RequirePerm>} />
          <Route path="types" element={<RequirePerm any={['documents.settings.configure']}><DocsTypes /></RequirePerm>} />
          <Route path="taxonomy" element={<RequirePerm any={['documents.settings.configure']}><DocsTaxonomy /></RequirePerm>} />
          <Route path="shares" element={<RequirePerm any={['documents.document.share']}><DocsShares /></RequirePerm>} />
          <Route path="usage" element={<RequirePerm any={['documents.knowledge.approve']}><DocsUsage /></RequirePerm>} />
          <Route path="settings" element={<RequirePerm any={['documents.settings.view']}><DocsSettings /></RequirePerm>} />
        </Route>
        <Route path="/communications" element={<InShell><CommsLayout /></InShell>}>
          <Route index element={<CommsHome />} />
          <Route path="preferences" element={<CommsPreferences />} />
          <Route path="conversations" element={<RequirePerm any={['communications.message.create']}><CommsConversations /></RequirePerm>} />
          <Route path="conversations/:id" element={<RequirePerm any={['communications.message.create', 'communications.content.review']}><CommsConversation /></RequirePerm>} />
          <Route path="channels" element={<RequirePerm any={['communications.channel.view']}><CommsChannels /></RequirePerm>} />
          <Route path="announcements" element={<RequirePerm any={['communications.announcement.view', 'communications.announcement.create']}><CommsAnnouncements /></RequirePerm>} />
          <Route path="meetings" element={<RequirePerm any={['communications.meeting.view']}><CommsMeetings /></RequirePerm>} />
          <Route path="correspondence" element={<RequirePerm any={['communications.correspondence.view']}><CommsCorrespondence /></RequirePerm>} />
          <Route path="broadcasts" element={<RequirePerm any={['communications.broadcast.view']}><CommsBroadcasts /></RequirePerm>} />
          <Route path="templates" element={<RequirePerm any={['communications.template.view']}><CommsTemplates /></RequirePerm>} />
          <Route path="health" element={<RequirePerm any={['communications.delivery.view']}><CommsHealth /></RequirePerm>} />
          <Route path="deliveries" element={<RequirePerm any={['communications.delivery.view']}><CommsDeliveries /></RequirePerm>} />
          <Route path="providers" element={<RequirePerm any={['communications.channel.view']}><CommsProviders /></RequirePerm>} />
          <Route path="admin/conversations" element={<RequirePerm any={['communications.channel.configure']}><CommsAdminConversations /></RequirePerm>} />
          <Route path="moderation" element={<RequirePerm any={['communications.message.moderate']}><CommsModeration /></RequirePerm>} />
          <Route path="settings" element={<RequirePerm any={['communications.settings.view']}><CommsSettings /></RequirePerm>} />
        </Route>
        <Route path="/administration" element={<InShell><AdminLayout /></InShell>}>
          <Route index element={<RequirePerm any={['system.health.view', 'system.settings.view']}><AdminHome /></RequirePerm>} />
          <Route path="settings" element={<RequirePerm any={['system.settings.view']}><AdminSettings /></RequirePerm>} />
          <Route path="changes" element={<RequirePerm any={['system.settings.view']}><AdminChanges /></RequirePerm>} />
          <Route path="numbering" element={<RequirePerm any={['system.settings.view']}><AdminNumbering /></RequirePerm>} />
          <Route path="modules" element={<RequirePerm any={['system.module.view']}><AdminModules /></RequirePerm>} />
          <Route path="flags" element={<RequirePerm any={['system.flag.view']}><AdminFlags /></RequirePerm>} />
          <Route path="directory" element={<RequirePerm any={['system.settings.view']}><AdminDirectory /></RequirePerm>} />
          <Route path="custom-fields" element={<RequirePerm any={['system.customization.view']}><AdminCustomFields /></RequirePerm>} />
          <Route path="picklists" element={<RequirePerm any={['system.customization.view']}><AdminPicklists /></RequirePerm>} />
          <Route path="layouts" element={<RequirePerm any={['system.customization.view']}><AdminLayouts /></RequirePerm>} />
          <Route path="health" element={<RequirePerm any={['system.health.view']}><AdminHealth /></RequirePerm>} />
          <Route path="jobs" element={<RequirePerm any={['system.job.view']}><AdminJobs /></RequirePerm>} />
          <Route path="job-runs" element={<RequirePerm any={['system.job.view']}><AdminJobRuns /></RequirePerm>} />
          <Route path="maintenance" element={<RequirePerm any={['system.maintenance.view']}><AdminMaintenance /></RequirePerm>} />
          <Route path="credentials" element={<RequirePerm any={['system.credential.view']}><AdminCredentials /></RequirePerm>} />
          <Route path="diagnostics" element={<RequirePerm any={['system.diagnostics.view']}><AdminDiagnostics /></RequirePerm>} />
          <Route path="configuration" element={<RequirePerm any={['system.configuration.export']}><AdminConfiguration /></RequirePerm>} />
          <Route path="history" element={<RequirePerm any={['system.settings.view']}><AdminHistory /></RequirePerm>} />
          <Route path="search" element={<RequirePerm any={['system.settings.view']}><AdminSearch /></RequirePerm>} />
        </Route>
        <Route path="/integrations" element={<InShell><IntLayout /></InShell>}>
          <Route index element={<RequirePerm any={['integrations.integration.view', 'integrations.monitor.view']}><IntHome /></RequirePerm>} />
          <Route path="catalog" element={<RequirePerm any={['integrations.integration.view']}><IntCatalog /></RequirePerm>} />
          <Route path="integrations" element={<RequirePerm any={['integrations.integration.view']}><IntList /></RequirePerm>} />
          <Route path="dependencies" element={<RequirePerm any={['integrations.integration.view']}><IntGraph /></RequirePerm>} />
          <Route path="connections" element={<RequirePerm any={['integrations.connection.view']}><IntConnections /></RequirePerm>} />
          <Route path="apis" element={<RequirePerm any={['integrations.api.view']}><IntApis /></RequirePerm>} />
          <Route path="api-clients" element={<RequirePerm any={['integrations.api.view']}><IntClients /></RequirePerm>} />
          <Route path="event-types" element={<RequirePerm any={['integrations.event.view']}><IntEventTypes /></RequirePerm>} />
          <Route path="events" element={<RequirePerm any={['integrations.event.view']}><IntStream /></RequirePerm>} />
          <Route path="subscriptions" element={<RequirePerm any={['integrations.event.view']}><IntSubs /></RequirePerm>} />
          <Route path="webhooks" element={<RequirePerm any={['integrations.webhook.view']}><IntWebhooks /></RequirePerm>} />
          <Route path="deliveries" element={<RequirePerm any={['integrations.event.view']}><IntDeliveries /></RequirePerm>} />
          <Route path="dead-letters" element={<RequirePerm any={['integrations.event.view']}><IntDlq /></RequirePerm>} />
          <Route path="inbound" element={<RequirePerm any={['integrations.webhook.view']}><IntInbound /></RequirePerm>} />
          <Route path="mappings" element={<RequirePerm any={['integrations.sync.view']}><IntMappings /></RequirePerm>} />
          <Route path="syncs" element={<RequirePerm any={['integrations.sync.view']}><IntSyncs /></RequirePerm>} />
          <Route path="conflicts" element={<RequirePerm any={['integrations.sync.view']}><IntConflicts /></RequirePerm>} />
          <Route path="reconciliation" element={<RequirePerm any={['integrations.sync.view']}><IntRecon /></RequirePerm>} />
          <Route path="monitoring" element={<RequirePerm any={['integrations.monitor.view']}><IntMonitoring /></RequirePerm>} />
          <Route path="logs" element={<RequirePerm any={['integrations.monitor.view']}><IntLogs /></RequirePerm>} />
          <Route path="console" element={<RequirePerm any={['integrations.integration.configure', 'integrations.event.manage', 'integrations.sync.manage']}><IntConsole /></RequirePerm>} />
          <Route path="search" element={<RequirePerm any={['integrations.integration.view']}><IntSearch /></RequirePerm>} />
        </Route>
        <Route path="/marketing" element={<InShell><MktLayout /></InShell>}>
          <Route index element={<RequirePerm any={['marketing.campaign.view']}><MktHome /></RequirePerm>} />
          <Route path="campaigns" element={<RequirePerm any={['marketing.campaign.view']}><MkCampaigns /></RequirePerm>} />
          <Route path="calendar" element={<RequirePerm any={['marketing.campaign.view']}><MkCalendar /></RequirePerm>} />
          <Route path="programs" element={<RequirePerm any={['marketing.plan.view']}><MkPrograms /></RequirePerm>} />
          <Route path="audiences" element={<RequirePerm any={['marketing.audience.view']}><MkAudiences /></RequirePerm>} />
          <Route path="content" element={<RequirePerm any={['marketing.content.view']}><MkContent /></RequirePerm>} />
          <Route path="journeys" element={<RequirePerm any={['marketing.automation.view']}><MkJourneys /></RequirePerm>} />
          <Route path="advertising" element={<RequirePerm any={['marketing.sponsored.view']}><MkAds /></RequirePerm>} />
          <Route path="referrals" element={<RequirePerm any={['marketing.campaign.view']}><MkReferrals /></RequirePerm>} />
          <Route path="analytics" element={<RequirePerm any={['marketing.analytics.view']}><MkAnalytics /></RequirePerm>} />
          <Route path="settings" element={<RequirePerm any={['marketing.settings.view']}><MkSettings /></RequirePerm>} />
        </Route>
        <Route path="/partners" element={<InShell><PartnersLayout /></InShell>}>
          <Route index element={<RequirePerm any={['partners.organization.view']}><PartnersHome /></RequirePerm>} />
          <Route path="accounts" element={<RequirePerm any={['partners.partner.view']}><RelAccounts /></RequirePerm>} />
          <Route path="support" element={<RequirePerm any={['cx.ticket.view', 'cx.ticket.edit', 'partners.case.view']}><RelSupport /></RequirePerm>} />
          <Route path="organizations" element={<RequirePerm any={['partners.organization.view']}><RelOrganizations /></RequirePerm>} />
          <Route path="relationships" element={<RequirePerm any={['partners.organization.view']}><RelRelationships /></RequirePerm>} />
          <Route path="onboarding" element={<RequirePerm any={['partners.onboarding.view']}><RelOnboarding /></RequirePerm>} />
          <Route path="compliance" element={<RequirePerm any={['partners.compliance.view']}><RelCompliance /></RequirePerm>} />
          <Route path="lifecycle" element={<RequirePerm any={['partners.lifecycle.request', 'partners.lifecycle.approve']}><RelLifecycle /></RequirePerm>} />
          <Route path="performance" element={<RequirePerm any={['partners.performance.view']}><RelPerformance /></RequirePerm>} />
          <Route path="cases" element={<RequirePerm any={['partners.case.view']}><RelCases /></RequirePerm>} />
          <Route path="terms" element={<RequirePerm any={['partners.terms.view']}><RelTerms /></RequirePerm>} />
          <Route path="risk" element={<RequirePerm any={['partners.risk.view']}><RelRiskFlags /></RequirePerm>} />
          <Route path="analytics" element={<RequirePerm any={['partners.analytics.view']}><RelAnalytics /></RequirePerm>} />
          <Route path="settings" element={<RequirePerm any={['partners.settings.view']}><RelSettings /></RequirePerm>} />
          <Route path="portal" element={<RequirePerm any={['partners.portal.use']}><RelPortal /></RequirePerm>} />
        </Route>
        <Route path="/supply-chain" element={<InShell><SupplyChainLayout /></InShell>}>
          <Route index element={<SupplyChainHome />} />
          <Route path="control-tower" element={<RequirePerm any={['supply_chain.overview.view']}><ScControlTower /></RequirePerm>} />
          <Route path="network" element={<RequirePerm any={['supply_chain.overview.view']}><ScNetwork /></RequirePerm>} />
          <Route path="shipments" element={<RequirePerm any={['supply_chain.shipment.view']}><ScShipments /></RequirePerm>} />
          <Route path="delivery" element={<RequirePerm any={['supply_chain.delivery.view']}><ScDelivery /></RequirePerm>} />
          <Route path="mobile" element={<RequirePerm any={['supply_chain.delivery.confirm']}><ScMobileDelivery /></RequirePerm>} />
          <Route path="inbound" element={<RequirePerm any={['supply_chain.inbound.view']}><ScInbound /></RequirePerm>} />
          <Route path="routes" element={<RequirePerm any={['supply_chain.route.view']}><ScRoutes /></RequirePerm>} />
          <Route path="returns" element={<RequirePerm any={['supply_chain.returns.view', 'supply_chain.shipment.view']}><ScReturns /></RequirePerm>} />
          <Route path="carriers" element={<RequirePerm any={['supply_chain.carrier.view']}><ScCarriers /></RequirePerm>} />
          <Route path="cost" element={<RequirePerm any={['supply_chain.cost.view']}><ScCost /></RequirePerm>} />
          <Route path="planning" element={<RequirePerm any={['supply_chain.plan.view']}><ScPlanning /></RequirePerm>} />
          <Route path="scenarios" element={<RequirePerm any={['supply_chain.plan.view']}><ScScenarios /></RequirePerm>} />
          <Route path="risk" element={<RequirePerm any={['supply_chain.risk.view']}><ScRisk /></RequirePerm>} />
          <Route path="exceptions" element={<RequirePerm any={['supply_chain.exception.view']}><ScExceptions /></RequirePerm>} />
          <Route path="analytics" element={<RequirePerm any={['supply_chain.analytics.view']}><ScAnalytics /></RequirePerm>} />
          <Route path="settings" element={<RequirePerm any={['supply_chain.settings.view']}><ScSettings /></RequirePerm>} />
        </Route>
        <Route path="/inventory" element={<InShell><InventoryLayout /></InShell>}>
          <Route index element={<InventoryHome />} />
          <Route path="items" element={<RequirePerm any={['inventory.item.view']}><InvItems /></RequirePerm>} />
          <Route path="stock" element={<RequirePerm any={['inventory.stock.view']}><InvStock /></RequirePerm>} />
          <Route path="ledger" element={<RequirePerm any={['inventory.stock.view']}><InvLedger /></RequirePerm>} />
          <Route path="partner-stock" element={<RequirePerm any={['inventory.partner_stock.view']}><InvPartnerStock /></RequirePerm>} />
          <Route path="warehouses" element={<RequirePerm any={['inventory.warehouse.view']}><InvWarehouses /></RequirePerm>} />
          <Route path="receiving" element={<RequirePerm any={['inventory.receipt.view']}><InvReceiving /></RequirePerm>} />
          <Route path="fulfillment" element={<RequirePerm any={['inventory.fulfillment.view']}><InvFulfillment /></RequirePerm>} />
          <Route path="transfers" element={<RequirePerm any={['inventory.transfer.view']}><InvTransfers /></RequirePerm>} />
          <Route path="operator" element={<RequirePerm any={['inventory.receipt.putaway', 'inventory.fulfillment.pick', 'inventory.count.count']}><InvOperator /></RequirePerm>} />
          <Route path="counts" element={<RequirePerm any={['inventory.count.view']}><InvCounts /></RequirePerm>} />
          <Route path="adjustments" element={<RequirePerm any={['inventory.adjustment.view']}><InvAdjustments /></RequirePerm>} />
          <Route path="quality" element={<RequirePerm any={['inventory.quality.view']}><InvQuality /></RequirePerm>} />
          <Route path="expiry" element={<RequirePerm any={['inventory.quality.view']}><InvExpiry /></RequirePerm>} />
          <Route path="returns" element={<RequirePerm any={['inventory.return.view']}><InvReturns /></RequirePerm>} />
          <Route path="replenishment" element={<RequirePerm any={['inventory.planning.view']}><InvReplenishment /></RequirePerm>} />
          <Route path="valuation" element={<RequirePerm any={['inventory.valuation.view']}><InvValuation /></RequirePerm>} />
          <Route path="analytics" element={<RequirePerm any={['inventory.analytics.view']}><InvAnalytics /></RequirePerm>} />
          <Route path="exceptions" element={<RequirePerm any={['inventory.exception.view']}><InvExceptions /></RequirePerm>} />
          <Route path="settings" element={<RequirePerm any={['inventory.settings.view']}><InvSettings /></RequirePerm>} />
        </Route>
        <Route path="/procurement" element={<InShell><ProcurementLayout /></InShell>}>
          <Route index element={<ProcurementHome />} />
          <Route path="requests" element={<ProcRequests />} />
          <Route path="conflicts" element={<ProcConflicts />} />
          <Route path="policies" element={<ProcPolicies />} />
          <Route path="sourcing" element={<RequirePerm any={['procurement.sourcing.view']}><ProcSourcing /></RequirePerm>} />
          <Route path="orders" element={<RequirePerm any={['procurement.order.view']}><ProcOrders /></RequirePerm>} />
          <Route path="recurring" element={<RequirePerm any={['procurement.order.view']}><ProcRecurring /></RequirePerm>} />
          <Route path="receiving" element={<RequirePerm any={['procurement.receipt.view', 'procurement.receipt.create']}><ProcReceiving /></RequirePerm>} />
          <Route path="suppliers" element={<RequirePerm any={['procurement.supplier.view']}><ProcSuppliers /></RequirePerm>} />
          <Route path="contracts" element={<RequirePerm any={['procurement.contract.view']}><ProcContracts /></RequirePerm>} />
          <Route path="exceptions" element={<RequirePerm any={['procurement.exception.view']}><ProcExceptions /></RequirePerm>} />
          <Route path="analytics" element={<RequirePerm any={['procurement.analytics.view']}><ProcAnalytics /></RequirePerm>} />
          <Route path="settings" element={<RequirePerm any={['procurement.settings.view']}><ProcSettings /></RequirePerm>} />
        </Route>
        <Route path="/access" element={<InShell><AccessLayout /></InShell>}>
          <Route index element={<AccessHome />} />
          <Route path="me" element={<MyAccess />} />
          <Route path="requests" element={<AccessRequests />} />
          <Route path="reviews" element={<AccessReviews />} />
          <Route path="emergency" element={<AccessEmergency />} />
          <Route path="effective" element={<RequirePerm any={['access.analysis.view']}><EffectiveAccess /></RequirePerm>} />
          <Route path="simulator" element={<RequirePerm any={['access.analysis.view']}><AccessSimulator /></RequirePerm>} />
          <Route path="who" element={<RequirePerm any={['access.analysis.view']}><AccessWhoHas /></RequirePerm>} />
          <Route path="compare" element={<RequirePerm any={['access.analysis.view']}><AccessCompare /></RequirePerm>} />
          <Route path="packages" element={<RequirePerm any={['access.package.view']}><AccessPackages /></RequirePerm>} />
          <Route path="sod" element={<RequirePerm any={['access.sod.view']}><AccessSoD /></RequirePerm>} />
          <Route path="privileged" element={<RequirePerm any={['access.analysis.view']}><AccessPrivileged /></RequirePerm>} />
          <Route path="hygiene" element={<RequirePerm any={['access.analysis.view']}><AccessHygiene /></RequirePerm>} />
          <Route path="security" element={<RequirePerm any={['identity.security.view']}><AccessSecurity /></RequirePerm>} />
        </Route>
        <Route path="/people" element={<InShell><PeopleLayout /></InShell>}>
          <Route index element={<HRHome />} />
          <Route path="me" element={<MyHR />} />
          <Route path="directory" element={<RequirePerm any={['people.directory.view']}><Directory /></RequirePerm>} />
          <Route path="org-chart" element={<RequirePerm any={['people.directory.view']}><OrgChart /></RequirePerm>} />
          <Route path="positions" element={<RequirePerm any={['people.position.view']}><Positions /></RequirePerm>} />
          <Route path="recruitment" element={<RequirePerm any={['people.recruitment.view']}><Recruitment /></RequirePerm>} />
          <Route path="candidates" element={<RequirePerm any={['people.candidate.view']}><Candidates /></RequirePerm>} />
          <Route path="interviews" element={<Interviews />} />
          <Route path="onboarding" element={<RequirePerm any={['people.onboarding.view']}><PeopleOnboarding /></RequirePerm>} />
          <Route path="attendance" element={<Attendance />} />
          <Route path="leave" element={<Leave />} />
          <Route path="performance" element={<Performance />} />
          <Route path="learning" element={<Learning />} />
          <Route path="compensation" element={<RequirePerm any={['people.payroll.view', 'people.benefit.view']}><Compensation /></RequirePerm>} />
          <Route path="engagement" element={<Engagement />} />
          <Route path="requests" element={<HRRequests />} />
          <Route path="cases" element={<RequirePerm any={['people.case.view']}><HRCases /></RequirePerm>} />
          <Route path="lifecycle" element={<RequirePerm any={['people.lifecycle.view', 'people.offboarding.view']}><Lifecycle /></RequirePerm>} />
          <Route path="analytics" element={<RequirePerm any={['people.analytics.view']}><HRAnalytics /></RequirePerm>} />
          <Route path="settings" element={<RequirePerm any={['people.settings.view', 'people.settings.configure']}><HRSettings /></RequirePerm>} />
          <Route path=":id" element={<Profile360 />} />
        </Route>
        <Route path="/m/:key" element={<InShell><ModulePage /></InShell>} />
        <Route path="/help" element={<InShell><HelpPage /></InShell>} />

        <Route path="/settings" element={<InShell><SettingsLayout /></InShell>}>
          <Route index element={<Navigate to="preferences" replace />} />
          <Route path="preferences" element={<PreferencesPage />} />
          <Route path="security" element={<SecurityPage />} />
          <Route path="organization" element={<RequirePerm any={['organization.unit.view']}><OrganizationPage /></RequirePerm>} />
          <Route path="users" element={<RequirePerm any={['identity.user.view']}><UsersPage /></RequirePerm>} />
          <Route path="users/:id" element={<RequirePerm any={['identity.user.view']}><UserDetailPage /></RequirePerm>} />
          <Route path="roles" element={<RequirePerm any={['access.role.view']}><RolesPage /></RequirePerm>} />
          <Route path="roles/:id" element={<RequirePerm any={['access.role.view']}><RoleDetailPage /></RequirePerm>} />
          <Route path="workflows" element={<RequirePerm any={['workflows.policy.view']}><WorkflowsPage /></RequirePerm>} />
          <Route path="audit" element={<RequirePerm any={['audit.event.view']}><AuditPage /></RequirePerm>} />
          <Route path="system" element={<RequirePerm any={['system.health.view']}><SystemPage /></RequirePerm>} />
          <Route path="integrations" element={<RequirePerm any={['integrations.integration.view']}><IntegrationsPage /></RequirePerm>} />
        </Route>

        <Route path="*" element={status === 'signed_in' ? <InShell><NotFound /></InShell> : <Navigate to="/login" replace />} />
      </Routes>
    </Suspense>
  );
}

function NotFound() {
  return (
    <div className="page-state">
      <Empty icon="search" title="Page not found" message="This address doesn’t exist in Click Business OS, or it moved." />
    </div>
  );
}
