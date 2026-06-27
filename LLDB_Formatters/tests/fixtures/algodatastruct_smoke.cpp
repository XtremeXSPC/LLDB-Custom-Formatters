#include <ads/lists/Doubly_Linked_List.hpp>
#include <ads/lists/Singly_Linked_List.hpp>
#include <ads/graphs/Graph_Adjacency_List.hpp>
#include <ads/graphs/Graph_Adjacency_Matrix.hpp>
#include <ads/trees/Complete_Binary_Tree.hpp>
#include <ads/trees/search/AVL_Tree.hpp>
#include <ads/trees/search/Binary_Search_Tree.hpp>
#include <ads/trees/search/Red_Black_Tree.hpp>

[[gnu::noinline]] void break_here() {}

int main() {
  ads::lists::SinglyLinkedList<int> ads_singly;
  ads_singly.push_back(10);
  ads_singly.push_back(20);
  ads_singly.push_back(30);

  ads::lists::DoublyLinkedList<int> ads_doubly;
  ads_doubly.push_back(40);
  ads_doubly.push_back(50);
  ads_doubly.push_back(60);

  ads::trees::BinarySearchTree<int> ads_bst;
  ads_bst.insert(2);
  ads_bst.insert(1);
  ads_bst.insert(3);

  ads::trees::AVLTree<int> ads_avl;
  ads_avl.insert(2);
  ads_avl.insert(1);
  ads_avl.insert(3);

  ads::trees::RedBlackTree<int> ads_red_black;
  ads_red_black.insert(2);
  ads_red_black.insert(1);
  ads_red_black.insert(3);

  ads::trees::CompleteBinaryTree<int> ads_complete;
  ads_complete.insert(2);
  ads_complete.insert(1);
  ads_complete.insert(3);

  ads::graphs::GraphAdjacencyList<int> ads_graph_list(true);
  auto list_v0 = ads_graph_list.add_vertex(10);
  auto list_v1 = ads_graph_list.add_vertex(20);
  auto list_v2 = ads_graph_list.add_vertex(30);
  ads_graph_list.add_edge(list_v0, list_v1);
  ads_graph_list.add_edge(list_v0, list_v2);

  ads::graphs::GraphAdjacencyMatrix<int> ads_graph_matrix(true);
  auto matrix_v0 = ads_graph_matrix.add_vertex(10);
  auto matrix_v1 = ads_graph_matrix.add_vertex(20);
  auto matrix_v2 = ads_graph_matrix.add_vertex(30);
  ads_graph_matrix.add_edge(matrix_v0, matrix_v1);
  ads_graph_matrix.add_edge(matrix_v0, matrix_v2);

  break_here();

  volatile auto keep_alive =
      ads_singly.size() + ads_doubly.size() + ads_bst.size() + ads_avl.size() +
      ads_red_black.size() + ads_complete.size() + ads_graph_list.num_vertices() +
      ads_graph_matrix.num_vertices();
  return static_cast<int>(keep_alive);
}
