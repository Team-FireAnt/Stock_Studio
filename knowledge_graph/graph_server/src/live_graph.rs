//! 답하는 중에도 통째로 바꿀 수 있는 그래프.

use std::sync::{Arc, PoisonError, RwLock};

use crate::graph::Graph;

pub struct LiveGraph {
    current: RwLock<Arc<Graph>>,
}

impl LiveGraph {
    pub fn new(graph: Graph) -> Self {
        Self {
            current: RwLock::new(Arc::new(graph)),
        }
    }

    /// 지금 그래프. 받은 뒤에 바뀌어도 받은 것은 그대로다.
    pub fn get(&self) -> Arc<Graph> {
        let current = self.current.read();
        Arc::clone(&current.unwrap_or_else(PoisonError::into_inner))
    }

    /// 잠그는 동안에는 가리키는 곳만 바꾸므로 묻는 쪽이 거의 기다리지 않는다.
    pub fn replace(&self, graph: Graph) {
        let graph = Arc::new(graph);
        let mut current = self.current.write().unwrap_or_else(PoisonError::into_inner);
        let old = std::mem::replace(&mut *current, graph);
        // 옛 그래프를 치우는 데 걸리는 시간만큼 묻는 쪽이 기다리지 않게 한다.
        drop(current);
        drop(old);
    }
}
