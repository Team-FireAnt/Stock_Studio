//! 어느 시각에 알려져 있던 공급사, 고객사, 근거를 찾는다.

use std::collections::{BTreeSet, HashMap};

use crate::relation::Relation;
use crate::trading::{TradingGap, TradingGaps};

// ---------------------------------------------------------------------------
// 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
// ---------------------------------------------------------------------------

/// 회사마다 자기가 산 계약과 판 계약의 번호를 들고 있다. 그래서 전체를
/// 훑지 않고 그 회사의 계약만 본다.
pub struct Graph {
    data_start: i64,
    /// 종목코드와 회사 이름.
    stocks: HashMap<String, String>,
    contracts: Vec<Contract>,
    bought: HashMap<String, Vec<usize>>,
    sold: HashMap<String, Vec<usize>>,
    trading: TradingGaps,
}

impl Graph {
    /// `relations`는 저장한 순서여야 한다. `known_at`이 같으면 나중 줄이 맞다.
    ///
    /// `stocks`는 종목코드와 회사 이름이다. 여기 없는 종목과 `data_start`보다 앞선 시각은 "모름"이다.
    pub fn new(
        data_start: i64,
        stocks: impl IntoIterator<Item = (String, String)>,
        relations: impl IntoIterator<Item = Relation>,
    ) -> Self {
        let mut graph = Self {
            data_start,
            stocks: stocks.into_iter().collect(),
            contracts: group_by_contract(relations),
            bought: HashMap::new(),
            sold: HashMap::new(),
            trading: TradingGaps::default(),
        };
        graph.connect_companies();
        graph
    }

    pub fn with_gaps(self, gaps: impl IntoIterator<Item = TradingGap>) -> Self {
        let trading = TradingGaps::new(gaps);
        Self { trading, ..self }
    }

    /// 화면에 줄 답에서만 쓴다. VM의 답은 이것과 상관없다.
    pub fn is_trading(&self, stock: &str, at: i64) -> bool {
        self.trading.is_trading(stock, at)
    }

    /// 종목코드 순서다.
    pub fn list_stocks(&self) -> Vec<&str> {
        let mut stocks: Vec<_> = self.stocks.keys().map(String::as_str).collect();
        stocks.sort_unstable();
        stocks
    }

    pub fn count_stocks(&self) -> usize {
        self.stocks.len()
    }

    pub fn count_relations(&self) -> usize {
        self.contracts
            .iter()
            .map(|contract| contract.lines.len())
            .sum()
    }

    pub fn find_name(&self, stock: &str) -> Option<&str> {
        self.stocks.get(stock).map(String::as_str)
    }

    /// 여기서 `false`면 관계가 없는 것이 아니라 모르는 것이다.
    pub fn is_known(&self, stock: &str, at: i64) -> bool {
        at >= self.data_start && self.stocks.contains_key(stock)
    }

    /// `stock`이 사거나 파는 계약. (처음 알려진 줄, 지금 맞는 줄)이다.
    pub fn find_contracts(&self, stock: &str, at: i64) -> Vec<(&Relation, &Relation)> {
        let sides = [&self.bought, &self.sold];
        sides
            .into_iter()
            .filter_map(|side| side.get(stock))
            .flatten()
            .filter_map(|&number| {
                let contract = &self.contracts[number];
                Some((contract.lines.first()?, contract.find_visible(at)?))
            })
            .filter(|(_, line)| line.buyer == stock || line.seller == stock)
            .collect()
    }

    /// `stock`에 파는 회사들. `None`은 모름, 빈 목록은 없음이다.
    pub fn find_suppliers(&self, stock: &str, at: i64) -> Option<Vec<&str>> {
        let relations = self.find_visible(&self.bought, stock, at);
        self.create_answer(stock, at, relations.map(|line| line.seller.as_str()))
    }

    /// `stock`이 파는 회사들. `None`은 모름, 빈 목록은 없음이다.
    pub fn find_customers(&self, stock: &str, at: i64) -> Option<Vec<&str>> {
        let relations = self
            .find_visible(&self.sold, stock, at)
            .filter(|line| line.seller == stock);
        self.create_answer(stock, at, relations.map(|line| line.buyer.as_str()))
    }

    /// `seller`가 `buyer`에게 판다는 근거. 계약마다 하나씩, 계약 번호 순서다.
    pub fn find_evidence(&self, seller: &str, buyer: &str, at: i64) -> Vec<&Relation> {
        let mut found: Vec<_> = self
            .find_visible(&self.bought, buyer, at)
            .filter(|line| line.seller == seller)
            .collect();
        found.sort_by(|left, right| left.contract_id.cmp(&right.contract_id));
        found
    }
}

// ---------------------------------------------------------------------------
// 도우미: 이 파일 안에서만 쓴다.
// ---------------------------------------------------------------------------

/// 계약 하나에서 사는 회사 하나에 대한 줄 전부. `known_at` 순서다.
struct Contract {
    lines: Vec<Relation>,
}

impl Contract {
    /// `at`까지 알려진 것 중 마지막 줄만 맞다. 그 앞 줄은 정정되기 전 내용이다.
    fn find_visible(&self, at: i64) -> Option<&Relation> {
        let known = self.lines.partition_point(|line| line.known_at <= at);
        let latest = self.lines[..known].last()?;
        latest.is_visible(at).then_some(latest)
    }
}

impl Graph {
    fn connect_companies(&mut self) {
        for (number, contract) in self.contracts.iter().enumerate() {
            let buyers: BTreeSet<_> = contract.lines.iter().map(|line| &line.buyer).collect();
            let sellers: BTreeSet<_> = contract.lines.iter().map(|line| &line.seller).collect();
            for buyer in buyers {
                self.bought.entry(buyer.clone()).or_default().push(number);
            }
            // 파는 회사의 종목코드가 바뀌면 한 계약에 둘이 있을 수 있다.
            for seller in sellers {
                self.sold.entry(seller.clone()).or_default().push(number);
            }
        }
    }

    fn find_visible<'a>(
        &'a self,
        side: &'a HashMap<String, Vec<usize>>,
        stock: &str,
        at: i64,
    ) -> impl Iterator<Item = &'a Relation> {
        side.get(stock)
            .into_iter()
            .flatten()
            .filter_map(move |&number| self.contracts[number].find_visible(at))
    }

    /// 같은 회사와 계약이 여럿이어도 한 번만 답한다. 종목코드 순서다.
    fn create_answer<'a>(
        &self,
        stock: &str,
        at: i64,
        companies: impl Iterator<Item = &'a str>,
    ) -> Option<Vec<&'a str>> {
        if !self.is_known(stock, at) {
            return None;
        }
        Some(companies.collect::<BTreeSet<_>>().into_iter().collect())
    }
}

fn group_by_contract(relations: impl IntoIterator<Item = Relation>) -> Vec<Contract> {
    let mut numbers: HashMap<(String, String), usize> = HashMap::new();
    let mut contracts: Vec<Contract> = Vec::new();
    for relation in relations {
        let key = (relation.contract_id.clone(), relation.buyer.clone());
        let number = *numbers.entry(key).or_insert_with(|| {
            contracts.push(Contract { lines: Vec::new() });
            contracts.len() - 1
        });
        contracts[number].lines.push(relation);
    }
    for contract in &mut contracts {
        // 같은 시각이면 저장한 순서가 그대로 남는 정렬이다.
        contract.lines.sort_by_key(|line| line.known_at);
    }
    contracts
}
