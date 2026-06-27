#include <ads/lists/Doubly_Linked_List.hpp>
#include <ads/lists/Singly_Linked_List.hpp>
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

  break_here();

  volatile auto keep_alive =
      ads_singly.size() + ads_doubly.size() + ads_bst.size() + ads_avl.size() +
      ads_red_black.size() + ads_complete.size();
  return static_cast<int>(keep_alive);
}
